import os
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from database import engine, SessionLocal
import models
from routers import tasks, users, notifications

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def _init_db():
    models.Base.metadata.create_all(bind=engine)

    owner_discord_id = os.getenv("OWNER_USER_ID")
    if not owner_discord_id:
        logger.warning("OWNER_USER_ID not set; skipping owner bootstrap")
        return

    db = SessionLocal()
    try:
        existing = db.query(models.User).filter_by(discord_user_id=owner_discord_id).first()
        if not existing:
            user = models.User(discord_user_id=owner_discord_id, display_name="Owner")
            db.add(user)
            db.flush()
            db.add(models.UserNotificationSettings(user_id=user.id))
            db.add(models.Project(owner_user_id=user.id, name="Default"))
            db.commit()
            logger.info("Bootstrapped owner user %s", owner_discord_id)
        else:
            if not existing.notification_settings:
                db.add(models.UserNotificationSettings(user_id=existing.id))
                db.commit()
            if not db.query(models.Project).filter_by(owner_user_id=existing.id, deleted_at=None).first():
                db.add(models.Project(owner_user_id=existing.id, name="Default"))
                db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _init_db()
    logger.info("Discord Task Manager API started")
    yield
    logger.info("Discord Task Manager API stopped")


app = FastAPI(title="Discord Task Manager API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(tasks.router)
app.include_router(users.router)
app.include_router(notifications.router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/notify", status_code=201)
def notify_entrypoint(body: dict):
    """Phase 3 external notify entrypoint — reserved for bridgework and other systems."""
    return {"status": "accepted"}
