import os
import logging
from typing import Optional, Any
import httpx

logger = logging.getLogger(__name__)

API_BASE_URL = os.getenv("API_BASE_URL", "http://api:8000")
API_TOKEN = os.getenv("API_TOKEN", "")


def _headers() -> dict:
    return {"Authorization": f"Bearer {API_TOKEN}", "Content-Type": "application/json"}


async def _get(path: str, params: dict = None) -> Any:
    async with httpx.AsyncClient(base_url=API_BASE_URL, timeout=10.0) as client:
        r = await client.get(path, params=params, headers=_headers())
        r.raise_for_status()
        return r.json()


async def _post(path: str, params: dict = None, body: dict = None) -> Any:
    async with httpx.AsyncClient(base_url=API_BASE_URL, timeout=10.0) as client:
        r = await client.post(path, params=params, json=body or {}, headers=_headers())
        r.raise_for_status()
        if r.status_code == 204:
            return None
        return r.json()


async def _patch(path: str, params: dict, body: dict) -> Any:
    async with httpx.AsyncClient(base_url=API_BASE_URL, timeout=10.0) as client:
        r = await client.patch(path, params=params, json=body, headers=_headers())
        r.raise_for_status()
        return r.json()


async def _delete(path: str, params: dict = None) -> None:
    async with httpx.AsyncClient(base_url=API_BASE_URL, timeout=10.0) as client:
        r = await client.delete(path, params=params, headers=_headers())
        r.raise_for_status()


# ── User ──────────────────────────────────────────────────────────────────────

async def ensure_user(discord_user_id: str) -> dict:
    return await _post("/users", body={"discord_user_id": discord_user_id})


async def get_user(discord_user_id: str) -> Optional[dict]:
    try:
        return await _get(f"/users/{discord_user_id}")
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            return None
        raise


# ── Task ──────────────────────────────────────────────────────────────────────

async def create_task(owner_discord_id: str, **kwargs) -> dict:
    return await _post("/tasks", body={"owner_discord_id": owner_discord_id, **kwargs})


async def list_tasks(
    owner_discord_id: str,
    filter: str = "all",
    tag: Optional[str] = None,
    sort: str = "due",
    page: int = 1,
    per_page: int = 10,
) -> dict:
    params: dict = {
        "owner_discord_id": owner_discord_id,
        "filter": filter,
        "sort": sort,
        "page": page,
        "per_page": per_page,
    }
    if tag:
        params["tag"] = tag
    return await _get("/tasks", params=params)


async def get_task(owner_discord_id: str, task_id: int) -> dict:
    return await _get(f"/tasks/{task_id}", params={"owner_discord_id": owner_discord_id})


async def update_task(owner_discord_id: str, task_id: int, **kwargs) -> dict:
    return await _patch(
        f"/tasks/{task_id}",
        params={"owner_discord_id": owner_discord_id},
        body={k: v for k, v in kwargs.items()},
    )


async def delete_task(owner_discord_id: str, task_id: int) -> None:
    await _delete(f"/tasks/{task_id}", params={"owner_discord_id": owner_discord_id})


async def complete_task(owner_discord_id: str, task_id: int) -> dict:
    return await _post(f"/tasks/{task_id}/complete", params={"owner_discord_id": owner_discord_id})


async def reopen_task(owner_discord_id: str, task_id: int) -> dict:
    return await _post(f"/tasks/{task_id}/reopen", params={"owner_discord_id": owner_discord_id})


async def snooze_task(owner_discord_id: str, task_id: int, snooze_until: str) -> dict:
    return await _post(
        f"/tasks/{task_id}/snooze",
        params={"owner_discord_id": owner_discord_id},
        body={"snooze_until": snooze_until},
    )


async def set_target(owner_discord_id: str, task_id: int, target_type: str) -> dict:
    return await _post(
        f"/tasks/{task_id}/set-target",
        params={"owner_discord_id": owner_discord_id},
        body={"target_type": target_type},
    )


async def get_summary(owner_discord_id: str) -> dict:
    return await _get("/tasks/summary", params={"owner_discord_id": owner_discord_id})


async def get_pending_notifications() -> list:
    return await _get("/tasks/pending-notifications")


async def mark_notified(task_id: int, offset_key: str, user_id: int) -> None:
    await _post("/notifications/sent", body={"task_id": task_id, "offset_key": offset_key, "user_id": user_id})
