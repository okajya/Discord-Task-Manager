from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from dependencies import verify_token
import models
import schemas

router = APIRouter(prefix="/users", tags=["users"], dependencies=[Depends(verify_token)])


def get_or_create_user(db: Session, discord_user_id: str) -> models.User:
    user = db.query(models.User).filter_by(discord_user_id=discord_user_id).first()
    if user:
        return user

    user = models.User(discord_user_id=discord_user_id)
    db.add(user)
    db.flush()
    db.add(models.UserNotificationSettings(user_id=user.id))
    db.add(models.Project(owner_user_id=user.id, name="Default"))
    db.commit()
    db.refresh(user)
    return user


@router.get("", response_model=list[schemas.UserResponse])
def list_users(db: Session = Depends(get_db)):
    return db.query(models.User).filter_by(active=1).all()


@router.post("", response_model=schemas.UserResponse, status_code=201)
def create_user(body: schemas.UserCreate, db: Session = Depends(get_db)):
    user = get_or_create_user(db, body.discord_user_id)
    if body.display_name:
        user.display_name = body.display_name
    if body.timezone:
        user.timezone = body.timezone
    db.commit()
    db.refresh(user)
    return user


@router.get("/{discord_user_id}", response_model=schemas.UserResponse)
def get_user(discord_user_id: str, db: Session = Depends(get_db)):
    user = db.query(models.User).filter_by(discord_user_id=discord_user_id).first()
    if not user:
        raise HTTPException(404, "User not found")
    return user


@router.get("/{discord_user_id}/notification-settings", response_model=schemas.NotificationSettingsResponse)
def get_notification_settings(discord_user_id: str, db: Session = Depends(get_db)):
    user = db.query(models.User).filter_by(discord_user_id=discord_user_id).first()
    if not user or not user.notification_settings:
        raise HTTPException(404, "Not found")
    return user.notification_settings


@router.patch("/{discord_user_id}/notification-settings", response_model=schemas.NotificationSettingsResponse)
def update_notification_settings(
    discord_user_id: str,
    body: schemas.NotificationSettingsUpdate,
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter_by(discord_user_id=discord_user_id).first()
    if not user or not user.notification_settings:
        raise HTTPException(404, "Not found")

    s = user.notification_settings
    for field, value in body.model_dump(exclude_none=True).items():
        if field == "skip_empty_summary" and isinstance(value, bool):
            setattr(s, field, 1 if value else 0)
        else:
            setattr(s, field, value)

    s.updated_at = datetime.now(timezone.utc).isoformat()
    db.commit()
    db.refresh(s)
    return s
