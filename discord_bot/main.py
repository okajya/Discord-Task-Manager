"""
Discord bot service.

Handles:
  - Slash commands (/task add/list/done/snooze/edit/delete/target)
  - Context menus (クイック追加, 詳細追加)
  - Persistent button interactions from notifications sent by the scheduler
  - Scheduled: per-minute pre-due notification check (backup to scheduler service)
  - Scheduled: daily summary (backup to scheduler service)

The scheduler service is authoritative for scheduling; this service provides
a secondary loop as a fallback.
"""
import os
import logging
import asyncio
import discord
from discord.ext import commands, tasks
import api_client
from utils import format_notification_content, parse_due_display, parse_snooze_duration

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
OWNER_DISCORD_ID = os.getenv("OWNER_USER_ID", "")

intents = discord.Intents.default()
intents.message_content = False

bot = commands.Bot(command_prefix="!", intents=intents)


# ── Persistent interaction handler ───────────────────────────────────────────

@bot.event
async def on_interaction(interaction: discord.Interaction):
    if interaction.type != discord.InteractionType.component:
        return

    custom_id: str = interaction.data.get("custom_id", "")
    discord_user_id = str(interaction.user.id)

    if custom_id.startswith("task_complete_"):
        task_id = int(custom_id.split("_")[2])
        await interaction.response.defer(ephemeral=True)
        try:
            task = await api_client.complete_task(discord_user_id, task_id)
            await interaction.followup.send(f"✅ タスク **#{task_id} {task['title']}** を完了しました！", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)

    elif custom_id.startswith("task_snooze_"):
        parts = custom_id.split("_", 3)
        task_id = int(parts[2])
        duration = parts[3]
        await interaction.response.defer(ephemeral=True)
        try:
            snooze_until = parse_snooze_duration(duration)
            await api_client.snooze_task(discord_user_id, task_id, snooze_until)
            await interaction.followup.send(f"😴 タスク #{task_id} をスヌーズしました。", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)

    elif custom_id.startswith("task_reopen_"):
        task_id = int(custom_id.split("_")[2])
        await interaction.response.defer(ephemeral=True)
        try:
            await api_client.reopen_task(discord_user_id, task_id)
            await interaction.followup.send(f"↩️ タスク #{task_id} を未完了に戻しました。", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)


# ── Scheduled tasks (secondary — scheduler service is primary) ────────────────

@tasks.loop(minutes=1)
async def heartbeat():
    logger.debug("Bot heartbeat OK")


@bot.event
async def on_ready():
    logger.info("Logged in as %s (id=%s)", bot.user, bot.user.id)
    await bot.load_extension("cogs.task_commands")
    await bot.load_extension("cogs.context_menus")
    try:
        synced = await bot.tree.sync()
        logger.info("Synced %d application commands", len(synced))
    except Exception as e:
        logger.error("Failed to sync commands: %s", e)

    heartbeat.start()


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise RuntimeError("DISCORD_TOKEN environment variable is required")
    bot.run(DISCORD_TOKEN, log_handler=None)
