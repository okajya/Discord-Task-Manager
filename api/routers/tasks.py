import json
from datetime import datetime, timedelta, timezone, date
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session
from database import get_db
from dependencies import verify_token
import models
import schemas

router = APIRouter(prefix="/tasks", tags=["tasks"], dependencies=[Depends(verify_token)])

PRIORITY_OFFSETS = {
    "high": ["3d", "1d", "3h", "1h"],
    "mid": ["1d", "1h"],
    "low": ["1h"],
}


def _parse_offset(s: str) -> timedelta:
    s = s.strip()
    if s.endswith("d"):
        return timedelta(days=int(s[:-1]))
    if s.endswith("h"):
        return timedelta(hours=int(s[:-1]))
    if s.endswith("m"):
        return timedelta(minutes=int(s[:-1]))
    raise ValueError(f"Invalid offset: {s}")


def _offsets_for_task(task: models.Task, default: str = "1d,1h") -> list[str]:
    raw = task.notify_offsets or ""
    if raw.strip():
        return [o.strip() for o in raw.split(",") if o.strip()]
    return PRIORITY_OFFSETS.get(task.priority, [o.strip() for o in default.split(",") if o.strip()])


def _require_user(discord_user_id: str, db: Session) -> models.User:
    user = db.query(models.User).filter_by(discord_user_id=discord_user_id, active=1).first()
    if not user:
        raise HTTPException(404, "User not found; call POST /users first")
    return user


def _require_task(task_id: int, user: models.User, db: Session) -> models.Task:
    task = (
        db.query(models.Task)
        .filter_by(id=task_id, owner_user_id=user.id, deleted_at=None)
        .first()
    )
    if not task:
        raise HTTPException(404, "Task not found")
    return task


def _log_event(db: Session, task_id: int, user_id: int, event_type: str, payload: dict, source: str = "api"):
    db.add(
        models.TaskEvent(
            task_id=task_id,
            user_id=user_id,
            event_type=event_type,
            payload=json.dumps(payload, ensure_ascii=False),
            source=source,
        )
    )


@router.post("", response_model=schemas.TaskResponse, status_code=201)
def create_task(body: schemas.TaskCreate, db: Session = Depends(get_db)):
    user = _require_user(body.owner_discord_id, db)
    project = db.query(models.Project).filter_by(owner_user_id=user.id, deleted_at=None).first()
    if not project:
        raise HTTPException(400, "No project found for user")

    task = models.Task(
        owner_user_id=user.id,
        project_id=project.id,
        title=body.title,
        description=body.description,
        due_at=body.due_at,
        due_is_date_only=1 if body.due_is_date_only else 0,
        priority=body.priority,
        tags=body.tags,
        notify_offsets=body.notify_offsets,
        source_message_url=body.source_message_url,
        source_guild_name=body.source_guild_name,
        source_channel_name=body.source_channel_name,
        source_author=body.source_author,
        target_type=body.target_type,
    )
    db.add(task)
    db.flush()
    _log_event(db, task.id, user.id, "created", {"title": body.title})
    db.commit()
    db.refresh(task)
    return task


@router.get("", response_model=schemas.TaskListResponse)
def list_tasks(
    owner_discord_id: str,
    filter: str = Query(default="all", pattern="^(all|today|overdue|done)$"),
    tag: Optional[str] = None,
    sort: str = Query(default="due", pattern="^(due|priority)$"),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    user = _require_user(owner_discord_id, db)
    now = datetime.now(timezone.utc)
    today_str = date.today().isoformat()
    tomorrow_str = (date.today() + timedelta(days=1)).isoformat()

    q = db.query(models.Task).filter_by(owner_user_id=user.id, deleted_at=None)

    if filter == "done":
        q = q.filter(models.Task.status == "done")
    elif filter == "today":
        q = q.filter(
            models.Task.status == "open",
            models.Task.due_at.isnot(None),
            models.Task.due_at >= today_str,
            models.Task.due_at < tomorrow_str,
        )
    elif filter == "overdue":
        q = q.filter(
            models.Task.status == "open",
            models.Task.due_at.isnot(None),
            models.Task.due_at < now.isoformat(),
        )
    else:
        q = q.filter(models.Task.status == "open")

    if tag:
        q = q.filter(models.Task.tags.contains(tag))

    total = q.count()

    if sort == "priority":
        priority_order = {"high": 0, "mid": 1, "low": 2}
        items_all = q.all()
        items_all.sort(key=lambda t: (priority_order.get(t.priority, 9), t.due_at or "z"))
        offset = (page - 1) * per_page
        return schemas.TaskListResponse(
            items=items_all[offset: offset + per_page], total=total, page=page, per_page=per_page
        )

    # Default: sort by due_at, no-deadline tasks last
    q = q.order_by(
        models.Task.due_at.is_(None),
        models.Task.due_at.asc(),
    )
    offset = (page - 1) * per_page
    items = q.offset(offset).limit(per_page).all()
    return schemas.TaskListResponse(items=items, total=total, page=page, per_page=per_page)


@router.get("/pending-notifications", response_model=list[schemas.PendingNotification])
def get_pending_notifications(db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    results: list[schemas.PendingNotification] = []

    tasks = (
        db.query(models.Task)
        .join(models.User, models.User.id == models.Task.owner_user_id)
        .filter(
            models.Task.status == "open",
            models.Task.due_at.isnot(None),
            models.Task.deleted_at.is_(None),
            or_(models.Task.snooze_until.is_(None), models.Task.snooze_until < now.isoformat()),
        )
        .all()
    )

    for task in tasks:
        default_offsets = "1d,1h"
        if task.owner.notification_settings:
            default_offsets = task.owner.notification_settings.default_notify_offsets or "1d,1h"

        try:
            due_dt = datetime.fromisoformat(task.due_at.replace("Z", "+00:00"))
            if due_dt.tzinfo is None:
                due_dt = due_dt.replace(tzinfo=timezone.utc)
        except (ValueError, AttributeError):
            continue

        if now >= due_dt:
            continue

        for offset_str in _offsets_for_task(task, default_offsets):
            try:
                delta = _parse_offset(offset_str)
            except ValueError:
                continue

            notify_at = due_dt - delta
            if notify_at > now:
                continue

            offset_key = f"{task.id}_{offset_str}"
            already = (
                db.query(models.NotificationSent)
                .filter_by(task_id=task.id, offset_key=offset_key)
                .first()
            )
            if already:
                continue

            results.append(
                schemas.PendingNotification(
                    task_id=task.id,
                    task_title=task.title,
                    due_at=task.due_at,
                    due_is_date_only=task.due_is_date_only,
                    priority=task.priority,
                    offset=offset_str,
                    offset_key=offset_key,
                    source_message_url=task.source_message_url,
                    source_guild_name=task.source_guild_name,
                    source_channel_name=task.source_channel_name,
                    source_author=task.source_author,
                    user_discord_id=task.owner.discord_user_id,
                    user_id=task.owner_user_id,
                )
            )

    return results


@router.get("/summary", response_model=schemas.DailySummaryResponse)
def get_summary(owner_discord_id: str, db: Session = Depends(get_db)):
    user = _require_user(owner_discord_id, db)
    now = datetime.now(timezone.utc)
    today_str = date.today().isoformat()
    tomorrow_str = (date.today() + timedelta(days=1)).isoformat()

    base = db.query(models.Task).filter_by(owner_user_id=user.id, deleted_at=None, status="open")

    today_due = base.filter(
        models.Task.due_at.isnot(None),
        models.Task.due_at >= today_str,
        models.Task.due_at < tomorrow_str,
    ).all()

    overdue = base.filter(
        models.Task.due_at.isnot(None),
        models.Task.due_at < now.isoformat(),
    ).all()

    high_priority_open = base.filter(
        models.Task.priority == "high",
        or_(models.Task.due_at.is_(None), models.Task.due_at >= now.isoformat()),
    ).all()

    no_deadline = base.filter(models.Task.due_at.is_(None)).all()

    is_empty = not (today_due or overdue or high_priority_open or no_deadline)

    return schemas.DailySummaryResponse(
        user_discord_id=user.discord_user_id,
        user_id=user.id,
        today_due=today_due,
        overdue=overdue,
        high_priority_open=high_priority_open,
        no_deadline=no_deadline,
        is_empty=is_empty,
    )


@router.get("/{task_id}", response_model=schemas.TaskResponse)
def get_task(task_id: int, owner_discord_id: str, db: Session = Depends(get_db)):
    user = _require_user(owner_discord_id, db)
    return _require_task(task_id, user, db)


@router.patch("/{task_id}", response_model=schemas.TaskResponse)
def update_task(task_id: int, owner_discord_id: str, body: schemas.TaskUpdate, db: Session = Depends(get_db)):
    user = _require_user(owner_discord_id, db)
    task = _require_task(task_id, user, db)

    for field, value in body.model_dump(exclude_none=True).items():
        if field == "due_is_date_only":
            setattr(task, field, 1 if value else 0)
        else:
            setattr(task, field, value)

    task.updated_at = datetime.now(timezone.utc).isoformat()
    _log_event(db, task.id, user.id, "updated", body.model_dump(exclude_none=True))
    db.commit()
    db.refresh(task)
    return task


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: int, owner_discord_id: str, db: Session = Depends(get_db)):
    user = _require_user(owner_discord_id, db)
    task = _require_task(task_id, user, db)
    task.deleted_at = datetime.now(timezone.utc).isoformat()
    task.updated_at = task.deleted_at
    _log_event(db, task.id, user.id, "deleted", {})
    db.commit()


@router.post("/{task_id}/complete", response_model=schemas.TaskResponse)
def complete_task(task_id: int, owner_discord_id: str, db: Session = Depends(get_db)):
    user = _require_user(owner_discord_id, db)
    task = _require_task(task_id, user, db)
    now_str = datetime.now(timezone.utc).isoformat()
    task.status = "done"
    task.completed_at = now_str
    task.updated_at = now_str
    _log_event(db, task.id, user.id, "completed", {})
    db.commit()
    db.refresh(task)
    return task


@router.post("/{task_id}/reopen", response_model=schemas.TaskResponse)
def reopen_task(task_id: int, owner_discord_id: str, db: Session = Depends(get_db)):
    user = _require_user(owner_discord_id, db)
    task = _require_task(task_id, user, db)
    task.status = "open"
    task.completed_at = None
    task.updated_at = datetime.now(timezone.utc).isoformat()
    _log_event(db, task.id, user.id, "reopened", {})
    db.commit()
    db.refresh(task)
    return task


@router.post("/{task_id}/snooze", response_model=schemas.TaskResponse)
def snooze_task(task_id: int, owner_discord_id: str, body: schemas.SnoozeRequest, db: Session = Depends(get_db)):
    user = _require_user(owner_discord_id, db)
    task = _require_task(task_id, user, db)
    task.snooze_until = body.snooze_until
    task.updated_at = datetime.now(timezone.utc).isoformat()
    _log_event(db, task.id, user.id, "snoozed", {"until": body.snooze_until})
    db.commit()
    db.refresh(task)
    return task


@router.post("/{task_id}/set-target", response_model=schemas.TaskResponse)
def set_target(task_id: int, owner_discord_id: str, body: schemas.SetTargetRequest, db: Session = Depends(get_db)):
    user = _require_user(owner_discord_id, db)
    task = _require_task(task_id, user, db)
    task.target_type = body.target_type
    task.updated_at = datetime.now(timezone.utc).isoformat()
    _log_event(db, task.id, user.id, "target_set", {"target_type": body.target_type})
    db.commit()
    db.refresh(task)
    return task
