"""
Standalone scheduler service.

Responsibilities:
  - Poll GET /tasks/pending-notifications every minute and send Discord DMs via REST API
  - Send overdue alerts (once per task) via Discord DM
  - Send daily summary DMs on schedule

This service uses the Discord REST API directly (no gateway connection) to send DMs.
This avoids token conflicts with the discord_bot service which holds the gateway connection.
"""
import os
import asyncio
import logging
from datetime import datetime, timedelta
import pytz
import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")
API_BASE_URL = os.getenv("API_BASE_URL", "http://api:8000")
API_TOKEN = os.getenv("API_TOKEN", "")
OWNER_DISCORD_ID = os.getenv("OWNER_USER_ID", "")
TIMEZONE = os.getenv("TIMEZONE", "Asia/Tokyo")
DAILY_SUMMARY_TIME = os.getenv("DAILY_SUMMARY_TIME", "08:00")
DAILY_SUMMARY_DAYS = os.getenv("DAILY_SUMMARY_DAYS", "MON,TUE,WED,THU,FRI,SAT,SUN")
SUMMARY_SKIP_EMPTY = os.getenv("SUMMARY_SKIP_EMPTY", "true").lower() == "true"

DISCORD_API = "https://discord.com/api/v10"
DAY_MAP = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}


def _api_headers() -> dict:
    return {"Authorization": f"Bearer {API_TOKEN}", "Content-Type": "application/json"}


def _discord_headers() -> dict:
    return {"Authorization": f"Bot {DISCORD_TOKEN}", "Content-Type": "application/json"}


async def _discord_open_dm(client: httpx.AsyncClient, user_id: str) -> str:
    r = await client.post(
        f"{DISCORD_API}/users/@me/channels",
        headers=_discord_headers(),
        json={"recipient_id": user_id},
        timeout=10.0,
    )
    r.raise_for_status()
    return r.json()["id"]


async def _discord_send(client: httpx.AsyncClient, channel_id: str, content: str, components: list = None):
    payload = {"content": content[:2000]}
    if components:
        payload["components"] = components
    r = await client.post(
        f"{DISCORD_API}/channels/{channel_id}/messages",
        headers=_discord_headers(),
        json=payload,
        timeout=10.0,
    )
    r.raise_for_status()


def _make_components(task_id: int) -> list:
    return [
        {
            "type": 1,
            "components": [
                {"type": 2, "style": 3, "label": "完了", "custom_id": f"task_complete_{task_id}", "emoji": {"name": "✅"}},
                {"type": 2, "style": 2, "label": "スヌーズ1h", "custom_id": f"task_snooze_{task_id}_1h", "emoji": {"name": "😴"}},
                {"type": 2, "style": 2, "label": "スヌーズ明日", "custom_id": f"task_snooze_{task_id}_tomorrow"},
            ],
        }
    ]


def _parse_due_display(due_at: str, due_is_date_only: int) -> str:
    if not due_at:
        return "期限なし"
    try:
        from datetime import timezone
        dt = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local = dt.astimezone(pytz.timezone(TIMEZONE))
        return local.strftime("%Y/%m/%d") if due_is_date_only else local.strftime("%Y/%m/%d %H:%M")
    except ValueError:
        return due_at


OFFSET_LABELS = {
    "3d": "3日前", "2d": "2日前", "1d": "1日前",
    "3h": "3時間前", "1h": "1時間前", "30m": "30分前", "15m": "15分前",
}


# ── Overdue tracking (in-memory, refreshed on restart) ───────────────────────
_alerted_overdue: set[int] = set()


async def job_check_notifications():
    """Send pre-due notifications for tasks returned by the API."""
    logger.debug("Running notification check")
    try:
        async with httpx.AsyncClient(base_url=API_BASE_URL) as client:
            r = await client.get("/tasks/pending-notifications", headers=_api_headers(), timeout=15.0)
            r.raise_for_status()
            pending = r.json()
    except Exception as e:
        logger.warning("Failed to fetch pending notifications: %s", e)
        return

    if not pending:
        return

    async with httpx.AsyncClient() as discord_client:
        for notif in pending:
            user_id_str = notif["user_discord_id"]
            task_id = notif["task_id"]
            offset = notif["offset"]
            offset_key = notif["offset_key"]
            api_user_id = notif["user_id"]

            label = OFFSET_LABELS.get(offset, f"{offset}前")
            lines = [f"⚠️ 期限まで{label}: **{notif['task_title']}**"]
            if notif.get("source_message_url"):
                lines.append(f"└ 元メッセージ: {notif['source_message_url']}")
            if notif.get("source_guild_name") or notif.get("source_channel_name"):
                lines.append(
                    f"└ サーバー: {notif.get('source_guild_name', '')} / #{notif.get('source_channel_name', '')}"
                )
            if notif.get("source_author"):
                lines.append(f"└ 依頼者: {notif['source_author']}")

            content = "\n".join(lines)
            components = _make_components(task_id)

            try:
                channel_id = await _discord_open_dm(discord_client, user_id_str)
                await _discord_send(discord_client, channel_id, content, components)

                async with httpx.AsyncClient(base_url=API_BASE_URL) as api_client:
                    await api_client.post(
                        "/notifications/sent",
                        headers=_api_headers(),
                        json={"task_id": task_id, "offset_key": offset_key, "user_id": api_user_id},
                        timeout=10.0,
                    )
                logger.info("Notified task=%d offset=%s user=%s", task_id, offset, user_id_str)
            except Exception as e:
                logger.warning("Failed to notify task=%d: %s", task_id, e)


async def job_check_overdue():
    """Send a one-time overdue alert when a task becomes past-due."""
    try:
        async with httpx.AsyncClient(base_url=API_BASE_URL) as client:
            r = await client.get(
                "/tasks",
                headers=_api_headers(),
                params={"owner_discord_id": OWNER_DISCORD_ID, "filter": "overdue", "per_page": 50},
                timeout=15.0,
            )
            r.raise_for_status()
            data = r.json()
    except Exception as e:
        logger.warning("Failed to fetch overdue tasks: %s", e)
        return

    overdue_tasks = data.get("items", [])
    if not overdue_tasks or not OWNER_DISCORD_ID:
        return

    async with httpx.AsyncClient() as discord_client:
        channel_id = None
        for task in overdue_tasks:
            task_id = task["id"]
            if task_id in _alerted_overdue:
                continue

            due_str = _parse_due_display(task.get("due_at"), task.get("due_is_date_only", 0))
            lines = [f"🚨 期限超過: **#{task_id} {task['title']}**", f"└ 期限: {due_str}"]
            if task.get("source_message_url"):
                lines.append(f"└ 元メッセージ: {task['source_message_url']}")
            content = "\n".join(lines)
            components = _make_components(task_id)

            try:
                if channel_id is None:
                    channel_id = await _discord_open_dm(discord_client, OWNER_DISCORD_ID)
                await _discord_send(discord_client, channel_id, content, components)
                _alerted_overdue.add(task_id)
                logger.info("Sent overdue alert task=%d", task_id)
            except Exception as e:
                logger.warning("Failed to send overdue alert task=%d: %s", task_id, e)


async def job_daily_summary():
    """Send the daily summary DM."""
    if not OWNER_DISCORD_ID:
        return

    try:
        async with httpx.AsyncClient(base_url=API_BASE_URL) as client:
            r = await client.get(
                "/tasks/summary",
                headers=_api_headers(),
                params={"owner_discord_id": OWNER_DISCORD_ID},
                timeout=15.0,
            )
            r.raise_for_status()
            data = r.json()
    except Exception as e:
        logger.warning("Failed to fetch summary: %s", e)
        return

    if SUMMARY_SKIP_EMPTY and data.get("is_empty"):
        logger.info("Daily summary: no tasks, skipping")
        return

    lines = ["📅 **おはようございます！本日のタスクサマリーです。**"]

    if data.get("overdue"):
        lines.append("\n🚨 **期限超過**")
        for t in data["overdue"]:
            due_str = _parse_due_display(t.get("due_at"), t.get("due_is_date_only", 0))
            lines.append(f"  • **#{t['id']}** {t['title']} ({due_str})")

    if data.get("today_due"):
        lines.append("\n📌 **本日期限**")
        for t in data["today_due"]:
            due_str = _parse_due_display(t.get("due_at"), t.get("due_is_date_only", 0))
            lines.append(f"  • **#{t['id']}** {t['title']} ({due_str})")

    if data.get("high_priority_open"):
        lines.append("\n🔴 **高優先度（未完了）**")
        for t in data["high_priority_open"]:
            due_str = _parse_due_display(t.get("due_at"), t.get("due_is_date_only", 0))
            lines.append(f"  • **#{t['id']}** {t['title']} ({due_str})")

    if data.get("no_deadline"):
        lines.append("\n📂 **期限なし**")
        for t in data["no_deadline"][:5]:
            lines.append(f"  • **#{t['id']}** {t['title']}")
        if len(data["no_deadline"]) > 5:
            lines.append(f"  ...他 {len(data['no_deadline']) - 5} 件")

    content = "\n".join(lines)

    try:
        async with httpx.AsyncClient() as discord_client:
            channel_id = await _discord_open_dm(discord_client, OWNER_DISCORD_ID)
            await _discord_send(discord_client, channel_id, content)
        logger.info("Sent daily summary")
    except Exception as e:
        logger.warning("Failed to send daily summary: %s", e)


async def _wait_for_api(max_wait: int = 60):
    """Wait until the API is reachable."""
    for attempt in range(max_wait // 5):
        try:
            async with httpx.AsyncClient(base_url=API_BASE_URL) as client:
                r = await client.get("/health", timeout=5.0)
                r.raise_for_status()
                logger.info("API is ready")
                return
        except Exception:
            logger.info("Waiting for API... attempt %d", attempt + 1)
            await asyncio.sleep(5)
    logger.warning("API did not become ready in %ds; starting anyway", max_wait)


async def main():
    await _wait_for_api()

    tz = pytz.timezone(TIMEZONE)
    h, m = map(int, DAILY_SUMMARY_TIME.split(":"))
    active_days = [day for day, idx in DAY_MAP.items() if idx in
                   {DAY_MAP[d.strip()] for d in DAILY_SUMMARY_DAYS.split(",") if d.strip() in DAY_MAP}]

    scheduler = AsyncIOScheduler(timezone=tz)
    scheduler.add_job(job_check_notifications, "interval", minutes=1, id="check_notifications")
    scheduler.add_job(job_check_overdue, "interval", minutes=5, id="check_overdue")
    scheduler.add_job(
        job_daily_summary,
        CronTrigger(hour=h, minute=m, day_of_week=",".join(active_days).lower(), timezone=tz),
        id="daily_summary",
    )

    scheduler.start()
    logger.info(
        "Scheduler started — summary at %s on %s", DAILY_SUMMARY_TIME, DAILY_SUMMARY_DAYS
    )

    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
