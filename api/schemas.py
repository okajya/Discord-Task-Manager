from typing import Optional, Any
from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    discord_user_id: str
    display_name: Optional[str] = None
    timezone: str = "Asia/Tokyo"


class NotificationSettingsUpdate(BaseModel):
    daily_summary_time: Optional[str] = None
    daily_summary_days: Optional[str] = None
    skip_empty_summary: Optional[bool] = None
    default_notify_offsets: Optional[str] = None
    quiet_hours_start: Optional[str] = None
    quiet_hours_end: Optional[str] = None


class UserResponse(BaseModel):
    id: int
    discord_user_id: str
    display_name: Optional[str]
    timezone: str
    created_at: str
    active: int

    model_config = {"from_attributes": True}


class NotificationSettingsResponse(BaseModel):
    daily_summary_time: str
    daily_summary_days: str
    skip_empty_summary: int
    default_notify_offsets: str
    quiet_hours_start: Optional[str]
    quiet_hours_end: Optional[str]

    model_config = {"from_attributes": True}


class TaskCreate(BaseModel):
    owner_discord_id: str
    title: str
    description: Optional[str] = None
    due_at: Optional[str] = None
    due_is_date_only: bool = False
    priority: str = Field(default="mid", pattern="^(high|mid|low)$")
    tags: Optional[str] = None
    notify_offsets: Optional[str] = None
    source_message_url: Optional[str] = None
    source_guild_name: Optional[str] = None
    source_channel_name: Optional[str] = None
    source_author: Optional[str] = None
    target_type: str = Field(default="none", pattern="^(none|personal_todo|task)$")


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    due_at: Optional[str] = None
    due_is_date_only: Optional[bool] = None
    priority: Optional[str] = Field(default=None, pattern="^(high|mid|low)$")
    tags: Optional[str] = None
    notify_offsets: Optional[str] = None


class SnoozeRequest(BaseModel):
    snooze_until: str


class SetTargetRequest(BaseModel):
    target_type: str = Field(pattern="^(none|personal_todo|task)$")


class TaskResponse(BaseModel):
    id: int
    owner_user_id: int
    project_id: int
    target_type: str
    sync_status: str
    title: str
    description: Optional[str]
    due_at: Optional[str]
    due_is_date_only: int
    priority: str
    tags: Optional[str]
    notify_offsets: Optional[str]
    source_message_url: Optional[str]
    source_guild_name: Optional[str]
    source_channel_name: Optional[str]
    source_author: Optional[str]
    status: str
    snooze_until: Optional[str]
    completed_at: Optional[str]
    created_at: str
    updated_at: Optional[str]

    model_config = {"from_attributes": True}


class TaskListResponse(BaseModel):
    items: list[TaskResponse]
    total: int
    page: int
    per_page: int


class PendingNotification(BaseModel):
    task_id: int
    task_title: str
    due_at: str
    due_is_date_only: int
    priority: str
    offset: str
    offset_key: str
    source_message_url: Optional[str]
    source_guild_name: Optional[str]
    source_channel_name: Optional[str]
    source_author: Optional[str]
    user_discord_id: str
    user_id: int


class MarkNotifiedRequest(BaseModel):
    task_id: int
    offset_key: str
    user_id: int


class NotifyRequest(BaseModel):
    user_id: int
    type: str
    payload: dict[str, Any]
    actions: Optional[list[dict[str, Any]]] = None
    scheduled_at: Optional[str] = None


class DailySummaryTask(BaseModel):
    id: int
    title: str
    due_at: Optional[str]
    due_is_date_only: int
    priority: str
    status: str
    source_message_url: Optional[str]
    source_guild_name: Optional[str]
    source_author: Optional[str]

    model_config = {"from_attributes": True}


class DailySummaryResponse(BaseModel):
    user_discord_id: str
    user_id: int
    today_due: list[DailySummaryTask]
    overdue: list[DailySummaryTask]
    high_priority_open: list[DailySummaryTask]
    no_deadline: list[DailySummaryTask]
    is_empty: bool
