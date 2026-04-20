from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from database import Base


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    discord_user_id = Column(String, unique=True, nullable=False)
    bridgework_user_id = Column(String)
    display_name = Column(String)
    timezone = Column(String, default="Asia/Tokyo")
    created_at = Column(String, default=_now)
    active = Column(Integer, default=1)

    notification_settings = relationship(
        "UserNotificationSettings", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    tasks = relationship("Task", back_populates="owner")
    projects = relationship("Project", back_populates="owner")


class UserNotificationSettings(Base):
    __tablename__ = "user_notification_settings"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    daily_summary_time = Column(String, default="08:00")
    daily_summary_days = Column(String, default="MON,TUE,WED,THU,FRI,SAT,SUN")
    skip_empty_summary = Column(Integer, default=1)
    default_notify_offsets = Column(String, default="1d,1h")
    quiet_hours_start = Column(String)
    quiet_hours_end = Column(String)
    updated_at = Column(String)

    user = relationship("User", back_populates="notification_settings")


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=False)
    external_system = Column(String)
    external_id = Column(String)
    created_at = Column(String, default=_now)
    updated_at = Column(String)
    deleted_at = Column(String)

    owner = relationship("User", back_populates="projects")
    tasks = relationship("Task", back_populates="project")


class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)

    target_type = Column(String, default="none")
    external_system = Column(String)
    external_id = Column(String)
    external_parent_id = Column(String)
    external_updated_at = Column(String)
    external_etag = Column(String)
    sync_status = Column(String, default="local")
    last_sync_at = Column(String)
    last_sync_error = Column(String)

    title = Column(String, nullable=False)
    description = Column(Text)
    due_at = Column(String)
    due_is_date_only = Column(Integer, default=0)
    priority = Column(String, default="mid")
    tags = Column(String)
    notify_offsets = Column(String)

    source_message_url = Column(String)
    source_guild_name = Column(String)
    source_channel_name = Column(String)
    source_author = Column(String)

    status = Column(String, default="open")
    snooze_until = Column(String)
    completed_at = Column(String)
    created_at = Column(String, default=_now)
    updated_at = Column(String)
    deleted_at = Column(String)

    owner = relationship("User", back_populates="tasks")
    project = relationship("Project", back_populates="tasks")

    __table_args__ = (UniqueConstraint("external_system", "external_id"),)


class NotificationSent(Base):
    __tablename__ = "notifications_sent"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    task_id = Column(Integer, nullable=False)
    offset_key = Column(String, nullable=False)
    channel = Column(String, default="discord_dm")
    sent_at = Column(String, nullable=False)

    __table_args__ = (UniqueConstraint("task_id", "offset_key"),)


class NotificationRequest(Base):
    __tablename__ = "notification_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    source = Column(String, nullable=False)
    type = Column(String, nullable=False)
    payload = Column(Text, nullable=False)
    status = Column(String, default="pending")
    scheduled_at = Column(String)
    sent_at = Column(String)
    retry_count = Column(Integer, default=0)
    last_error = Column(String)
    created_at = Column(String, default=_now)


class TaskEvent(Base):
    __tablename__ = "task_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    event_type = Column(String, nullable=False)
    payload = Column(Text)
    source = Column(String, nullable=False)
    occurred_at = Column(String, default=_now)


class SyncTarget(Base):
    __tablename__ = "sync_targets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    system = Column(String, nullable=False)
    target_type = Column(String, nullable=False)
    target_widget_id = Column(String)
    default_for_quick_add = Column(Integer, default=0)
    active = Column(Integer, default=1)
    created_at = Column(String, default=_now)
