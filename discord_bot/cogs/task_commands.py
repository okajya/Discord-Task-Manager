import discord
from discord import app_commands
from discord.ext import commands
from typing import Optional
import api_client
from utils import format_task_embed, parse_due_display, parse_snooze_duration, PRIORITY_LABEL


class EditTaskModal(discord.ui.Modal, title="タスクを編集"):
    task_title = discord.ui.TextInput(label="タイトル", max_length=200)
    due_date = discord.ui.TextInput(
        label="期限日 (YYYY-MM-DD)", placeholder="2025-12-31", required=False, max_length=10
    )
    due_time = discord.ui.TextInput(
        label="期限時刻 (HH:MM)", placeholder="17:00", required=False, max_length=5
    )
    priority_input = discord.ui.TextInput(
        label="優先度 (high/mid/low)", placeholder="mid", required=False, max_length=4
    )
    memo = discord.ui.TextInput(
        label="メモ", style=discord.TextStyle.paragraph, required=False, max_length=500
    )

    def __init__(self, task: dict, owner_discord_id: str):
        super().__init__()
        self.task_id = task["id"]
        self.owner_discord_id = owner_discord_id
        self.task_title.default = task["title"]
        self.priority_input.default = task.get("priority", "mid")
        self.memo.default = task.get("description") or ""

        due_at = task.get("due_at")
        if due_at:
            try:
                from datetime import datetime, timezone
                import pytz
                dt = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                from utils import TIMEZONE
                local = dt.astimezone(pytz.timezone(TIMEZONE))
                self.due_date.default = local.strftime("%Y-%m-%d")
                if not task.get("due_is_date_only"):
                    self.due_time.default = local.strftime("%H:%M")
            except Exception:
                pass

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        due_at = None
        due_is_date_only = None
        raw_date = self.due_date.value.strip()
        raw_time = self.due_time.value.strip()

        if raw_date:
            if raw_time:
                due_at = f"{raw_date}T{raw_time}:00+09:00"
                due_is_date_only = False
            else:
                due_at = f"{raw_date}T00:00:00+09:00"
                due_is_date_only = True

        priority = self.priority_input.value.strip() or None
        if priority and priority not in ("high", "mid", "low"):
            priority = None

        update = {}
        if self.task_title.value.strip():
            update["title"] = self.task_title.value.strip()
        if due_at is not None:
            update["due_at"] = due_at
        if due_is_date_only is not None:
            update["due_is_date_only"] = due_is_date_only
        if priority:
            update["priority"] = priority
        desc = self.memo.value.strip()
        update["description"] = desc if desc else None

        try:
            task = await api_client.update_task(self.owner_discord_id, self.task_id, **update)
            embed = discord.Embed.from_dict(format_task_embed(task))
            await interaction.followup.send("✏️ タスクを更新しました！", embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)


class TaskListView(discord.ui.View):
    def __init__(self, owner_discord_id: str, filter: str, page: int, total: int, per_page: int):
        super().__init__(timeout=120)
        self.owner_discord_id = owner_discord_id
        self.filter = filter
        self.page = page
        self.total = total
        self.per_page = per_page
        self._update_buttons()

    def _update_buttons(self):
        max_page = max(1, (self.total + self.per_page - 1) // self.per_page)
        self.prev_btn.disabled = self.page <= 1
        self.next_btn.disabled = self.page >= max_page

    @discord.ui.button(label="◀ 前へ", style=discord.ButtonStyle.secondary)
    async def prev_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page -= 1
        await self._refresh(interaction)

    @discord.ui.button(label="次へ ▶", style=discord.ButtonStyle.secondary)
    async def next_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page += 1
        await self._refresh(interaction)

    async def _refresh(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        data = await api_client.list_tasks(self.owner_discord_id, filter=self.filter, page=self.page)
        self.total = data["total"]
        self._update_buttons()
        embed = _build_list_embed(data, self.filter, self.page)
        await interaction.edit_original_response(embed=embed, view=self)


def _build_list_embed(data: dict, filter: str, page: int) -> discord.Embed:
    filter_labels = {
        "all": "全タスク", "today": "本日期限", "overdue": "期限超過", "done": "完了済み"
    }
    embed = discord.Embed(
        title=f"📋 タスク一覧 — {filter_labels.get(filter, filter)}",
        color=0x5865F2,
    )
    items = data.get("items", [])
    total = data.get("total", 0)
    per_page = data.get("per_page", 10)
    max_page = max(1, (total + per_page - 1) // per_page)

    if not items:
        embed.description = "タスクはありません。"
    else:
        lines = []
        for t in items:
            due_str = parse_due_display(t.get("due_at"), t.get("due_is_date_only", 0))
            pri = PRIORITY_LABEL.get(t.get("priority", "mid"), "")
            status_icon = "✅" if t.get("status") == "done" else "🔲"
            lines.append(f"{status_icon} **#{t['id']}** {t['title']}\n　{pri} ｜ {due_str}")
        embed.description = "\n\n".join(lines)

    embed.set_footer(text=f"ページ {page}/{max_page}  合計 {total} 件")
    return embed


class ConfirmDeleteView(discord.ui.View):
    def __init__(self, task_id: int, owner_discord_id: str):
        super().__init__(timeout=60)
        self.task_id = task_id
        self.owner_discord_id = owner_discord_id

    @discord.ui.button(label="削除する", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        try:
            await api_client.delete_task(self.owner_discord_id, self.task_id)
            await interaction.followup.send(f"🗑️ タスク #{self.task_id} を削除しました。", ephemeral=True)
            self.stop()
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)

    @discord.ui.button(label="キャンセル", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("削除をキャンセルしました。", ephemeral=True)
        self.stop()


class TaskCommandsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    task_group = app_commands.Group(name="task", description="タスク管理コマンド")

    @task_group.command(name="add", description="新しいタスクを追加します")
    @app_commands.describe(
        title="タスクのタイトル",
        due="期限 (YYYY-MM-DD または YYYY-MM-DDTHH:MM)",
        priority="優先度 (high/mid/low)",
        tags="タグ (カンマ区切り)",
    )
    async def task_add(
        self,
        interaction: discord.Interaction,
        title: str,
        due: Optional[str] = None,
        priority: Optional[str] = "mid",
        tags: Optional[str] = None,
    ):
        await interaction.response.defer(ephemeral=True)
        await api_client.ensure_user(str(interaction.user.id))

        due_at = None
        due_is_date_only = False
        if due:
            if "T" in due or " " in due:
                due_at = due.replace(" ", "T")
                if "+" not in due_at and "Z" not in due_at:
                    due_at += "+09:00"
            else:
                due_at = f"{due}T00:00:00+09:00"
                due_is_date_only = True

        if priority not in ("high", "mid", "low"):
            priority = "mid"

        try:
            task = await api_client.create_task(
                owner_discord_id=str(interaction.user.id),
                title=title,
                due_at=due_at,
                due_is_date_only=due_is_date_only,
                priority=priority,
                tags=tags,
            )
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)
            return

        embed = discord.Embed.from_dict(format_task_embed(task))
        await interaction.followup.send("✅ タスクを追加しました！", embed=embed, ephemeral=True)

    @task_group.command(name="list", description="タスク一覧を表示します")
    @app_commands.describe(
        filter="絞り込み (all/today/overdue/done)",
        sort="並び順 (due/priority)",
        tag="タグで絞り込み",
    )
    async def task_list(
        self,
        interaction: discord.Interaction,
        filter: Optional[str] = "all",
        sort: Optional[str] = "due",
        tag: Optional[str] = None,
    ):
        await interaction.response.defer(ephemeral=True)
        await api_client.ensure_user(str(interaction.user.id))

        if filter not in ("all", "today", "overdue", "done"):
            filter = "all"
        if sort not in ("due", "priority"):
            sort = "due"

        try:
            data = await api_client.list_tasks(
                str(interaction.user.id), filter=filter, tag=tag, sort=sort, page=1
            )
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)
            return

        embed = _build_list_embed(data, filter, 1)
        view = TaskListView(
            str(interaction.user.id), filter, 1, data["total"], data["per_page"]
        )
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    @task_group.command(name="done", description="タスクを完了にします")
    @app_commands.describe(task_id="完了にするタスクのID")
    async def task_done(self, interaction: discord.Interaction, task_id: int):
        await interaction.response.defer(ephemeral=True)
        try:
            task = await api_client.complete_task(str(interaction.user.id), task_id)
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)
            return

        view = ReopenView(task_id, str(interaction.user.id))
        await interaction.followup.send(
            f"✅ タスク **#{task_id} {task['title']}** を完了しました！", view=view, ephemeral=True
        )

    @task_group.command(name="snooze", description="タスクをスヌーズします")
    @app_commands.describe(
        task_id="スヌーズするタスクのID",
        duration="スヌーズ期間 (例: 1h, 3h, 30m, tomorrow, 2d, 1w)",
    )
    async def task_snooze(self, interaction: discord.Interaction, task_id: int, duration: str):
        await interaction.response.defer(ephemeral=True)
        try:
            snooze_until = parse_snooze_duration(duration)
            task = await api_client.snooze_task(str(interaction.user.id), task_id, snooze_until)
            snooze_display = parse_due_display(task["snooze_until"], 0)
            await interaction.followup.send(
                f"😴 タスク **#{task_id}** を {snooze_display} までスヌーズしました。", ephemeral=True
            )
        except ValueError as e:
            await interaction.followup.send(f"スヌーズ期間の形式が正しくありません: {e}", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)

    @task_group.command(name="edit", description="タスクを編集します")
    @app_commands.describe(task_id="編集するタスクのID")
    async def task_edit(self, interaction: discord.Interaction, task_id: int):
        try:
            task = await api_client.get_task(str(interaction.user.id), task_id)
        except Exception as e:
            await interaction.response.send_message(f"エラー: {e}", ephemeral=True)
            return
        modal = EditTaskModal(task, str(interaction.user.id))
        await interaction.response.send_modal(modal)

    @task_group.command(name="delete", description="タスクを削除します")
    @app_commands.describe(task_id="削除するタスクのID")
    async def task_delete(self, interaction: discord.Interaction, task_id: int):
        await interaction.response.defer(ephemeral=True)
        try:
            task = await api_client.get_task(str(interaction.user.id), task_id)
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)
            return

        view = ConfirmDeleteView(task_id, str(interaction.user.id))
        await interaction.followup.send(
            f"⚠️ タスク **#{task_id} {task['title']}** を削除しますか？この操作は取り消せません。",
            view=view,
            ephemeral=True,
        )

    @task_group.command(name="target", description="タスクの同期先を設定します")
    @app_commands.describe(
        task_id="設定するタスクのID",
        target="同期先 (none/personal_todo/task)",
    )
    async def task_target(self, interaction: discord.Interaction, task_id: int, target: str):
        await interaction.response.defer(ephemeral=True)
        if target not in ("none", "personal_todo", "task"):
            await interaction.followup.send("同期先は none / personal_todo / task のいずれかを指定してください。", ephemeral=True)
            return
        try:
            await api_client.set_target(str(interaction.user.id), task_id, target)
            await interaction.followup.send(f"🔗 タスク #{task_id} の同期先を **{target}** に設定しました。", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)


class ReopenView(discord.ui.View):
    def __init__(self, task_id: int, owner_discord_id: str):
        super().__init__(timeout=60)
        self.task_id = task_id
        self.owner_discord_id = owner_discord_id

    @discord.ui.button(label="取り消す", style=discord.ButtonStyle.secondary, emoji="↩️")
    async def reopen(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        try:
            await api_client.reopen_task(self.owner_discord_id, self.task_id)
            await interaction.followup.send(f"↩️ タスク #{self.task_id} を未完了に戻しました。", ephemeral=True)
            self.stop()
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)


async def setup(bot: commands.Bot):
    cog = TaskCommandsCog(bot)
    bot.tree.add_command(cog.task_group)
    await bot.add_cog(cog)
