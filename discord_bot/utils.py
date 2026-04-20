import os
from datetime import datetime, timedelta, timezone
from typing import Optional
import pytz

TIMEZONE = os.getenv("TIMEZONE", "Asia/Tokyo")
DAILY_SUMMARY_TIME = os.getenv("DAILY_SUMMARY_TIME", "08:00")

PRIORITY_LABEL = {"high": "🔴 高", "mid": "🟡 中", "low": "🟢 低"}
STATUS_LABEL = {"open": "未完了", "done": "完了"}

DAY_ABBR = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}


def local_tz() -> pytz.BaseTzInfo:
    return pytz.timezone(TIMEZONE)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(local_tz())


def parse_due_display(due_at: Optional[str], due_is_date_only: int) -> str:
    if not due_at:
        return "期限なし"
    try:
        dt = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local = to_local(dt)
        if due_is_date_only:
            return local.strftime("%Y/%m/%d")
        return local.strftime("%Y/%m/%d %H:%M")
    except ValueError:
        return due_at


def parse_snooze_duration(duration: str) -> str:
    """Return ISO UTC datetime string for the snooze end time."""
    tz = local_tz()
    now = datetime.now(tz)

    if duration == "tomorrow":
        h, m = map(int, DAILY_SUMMARY_TIME.split(":"))
        target = (now + timedelta(days=1)).replace(hour=h, minute=m, second=0, microsecond=0)
    elif duration.endswith("m"):
        target = now + timedelta(minutes=int(duration[:-1]))
    elif duration.endswith("h"):
        target = now + timedelta(hours=int(duration[:-1]))
    elif duration.endswith("d"):
        target = now + timedelta(days=int(duration[:-1]))
    elif duration.endswith("w"):
        target = now + timedelta(weeks=int(duration[:-1]))
    else:
        target = datetime.fromisoformat(duration)
        if target.tzinfo is None:
            target = tz.localize(target)

    return target.astimezone(timezone.utc).isoformat()


def format_task_embed(task: dict) -> dict:
    """Build a Discord embed dict for a task."""
    due_str = parse_due_display(task.get("due_at"), task.get("due_is_date_only", 0))
    priority = task.get("priority", "mid")
    priority_label = PRIORITY_LABEL.get(priority, priority)

    fields = [
        {"name": "期限", "value": due_str, "inline": True},
        {"name": "優先度", "value": priority_label, "inline": True},
    ]
    if task.get("tags"):
        fields.append({"name": "タグ", "value": task["tags"], "inline": True})
    if task.get("source_guild_name") or task.get("source_channel_name"):
        server_info = f"{task.get('source_guild_name', '')} / #{task.get('source_channel_name', '')}"
        fields.append({"name": "サーバー", "value": server_info.strip(" /"), "inline": False})
    if task.get("source_author"):
        fields.append({"name": "依頼者", "value": task["source_author"], "inline": True})
    if task.get("description"):
        fields.append({"name": "メモ", "value": task["description"][:500], "inline": False})

    color = {"high": 0xED4245, "mid": 0xFEE75C, "low": 0x57F287}.get(priority, 0x5865F2)

    embed = {
        "title": f"#{task['id']} {task['title']}",
        "color": color,
        "fields": fields,
        "footer": {"text": f"ステータス: {STATUS_LABEL.get(task.get('status', 'open'), task.get('status', ''))}"},
    }
    if task.get("source_message_url"):
        embed["url"] = task["source_message_url"]

    return embed


def format_notification_content(task: dict, offset: str) -> str:
    """Build the text content for a due-soon notification."""
    offset_labels = {
        "3d": "3日前", "2d": "2日前", "1d": "1日前",
        "3h": "3時間前", "1h": "1時間前", "30m": "30分前", "15m": "15分前",
    }
    label = offset_labels.get(offset, f"{offset}前")
    lines = [f"⚠️ 期限まで{label}: **{task['task_title']}**"]
    if task.get("source_message_url"):
        lines.append(f"└ 元メッセージ: {task['source_message_url']}")
    if task.get("source_guild_name") or task.get("source_channel_name"):
        lines.append(f"└ サーバー: {task.get('source_guild_name', '')} / #{task.get('source_channel_name', '')}")
    if task.get("source_author"):
        lines.append(f"└ 依頼者: {task['source_author']}")
    return "\n".join(lines)


def format_overdue_content(task: dict) -> str:
    lines = [f"🚨 期限超過: **{task['task_title']}**"]
    due_str = parse_due_display(task.get("due_at"), task.get("due_is_date_only", 0))
    lines.append(f"└ 期限: {due_str}")
    if task.get("source_message_url"):
        lines.append(f"└ 元メッセージ: {task['source_message_url']}")
    return "\n".join(lines)
