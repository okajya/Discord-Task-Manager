import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from database import get_db
from dependencies import verify_token
import models
import schemas

router = APIRouter(prefix="/notifications", tags=["notifications"], dependencies=[Depends(verify_token)])


@router.post("/sent", status_code=204)
def mark_sent(body: schemas.MarkNotifiedRequest, db: Session = Depends(get_db)):
    existing = (
        db.query(models.NotificationSent)
        .filter_by(task_id=body.task_id, offset_key=body.offset_key)
        .first()
    )
    if not existing:
        db.add(
            models.NotificationSent(
                user_id=body.user_id,
                task_id=body.task_id,
                offset_key=body.offset_key,
                sent_at=datetime.now(timezone.utc).isoformat(),
            )
        )
        db.commit()


@router.post("/request", response_model=dict, status_code=201)
def create_notify_request(body: schemas.NotifyRequest, db: Session = Depends(get_db)):
    req = models.NotificationRequest(
        user_id=body.user_id,
        source="internal",
        type=body.type,
        payload=json.dumps(body.payload, ensure_ascii=False),
        scheduled_at=body.scheduled_at,
        status="pending",
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return {"id": req.id, "status": req.status}
