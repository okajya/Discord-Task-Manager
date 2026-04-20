import discord
from discord import app_commands
from discord.ext import commands
import api_client
from utils import format_task_embed


class TaskDetailModal(discord.ui.Modal, title="タスクの詳細設定"):
    task_title = discord.ui.TextInput(label="タイトル", max_length=200, required=True)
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

    def __init__(self, message: discord.Message, default_title: str = ""):
        super().__init__()
        self.source_message = message
        self.task_title.default = default_title[:200] if default_title else ""

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        due_at = None
        due_is_date_only = False
        raw_date = self.due_date.value.strip()
        raw_time = self.due_time.value.strip()

        if raw_date:
            if raw_time:
                due_at = f"{raw_date}T{raw_time}:00+09:00"
            else:
                due_at = f"{raw_date}T00:00:00+09:00"
                due_is_date_only = True

        priority = self.priority_input.value.strip() or "mid"
        if priority not in ("high", "mid", "low"):
            priority = "mid"

        try:
            task = await api_client.create_task(
                owner_discord_id=str(interaction.user.id),
                title=self.task_title.value.strip(),
                description=self.memo.value.strip() or None,
                due_at=due_at,
                due_is_date_only=due_is_date_only,
                priority=priority,
                source_message_url=self.source_message.jump_url,
                source_guild_name=self.source_message.guild.name if self.source_message.guild else None,
                source_channel_name=self.source_message.channel.name if hasattr(self.source_message.channel, "name") else None,
                source_author=str(self.source_message.author),
            )
        except Exception as e:
            await interaction.followup.send(f"エラーが発生しました: {e}", ephemeral=True)
            return

        embed = discord.Embed.from_dict(format_task_embed(task))
        await interaction.followup.send("✅ タスクを登録しました！", embed=embed, ephemeral=True)


class ContextMenusCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._add_context_menus()

    def _add_context_menus(self):
        @app_commands.context_menu(name="タスク クイック追加")
        async def quick_add(interaction: discord.Interaction, message: discord.Message):
            await interaction.response.defer(ephemeral=True)
            await api_client.ensure_user(str(interaction.user.id))

            msg_content = message.content or message.embeds[0].title if message.embeds else ""
            title = (msg_content[:100] if msg_content else f"メッセージ from {message.author}").strip()

            try:
                task = await api_client.create_task(
                    owner_discord_id=str(interaction.user.id),
                    title=title or "無題のタスク",
                    source_message_url=message.jump_url,
                    source_guild_name=message.guild.name if message.guild else None,
                    source_channel_name=message.channel.name if hasattr(message.channel, "name") else None,
                    source_author=str(message.author),
                )
            except Exception as e:
                await interaction.followup.send(f"エラーが発生しました: {e}", ephemeral=True)
                return

            view = QuickAddView(task["id"], str(interaction.user.id))
            embed = discord.Embed.from_dict(format_task_embed(task))
            await interaction.followup.send(
                "⚡ タスクをクイック追加しました！", embed=embed, view=view, ephemeral=True
            )

        @app_commands.context_menu(name="タスク 詳細追加")
        async def detail_add(interaction: discord.Interaction, message: discord.Message):
            await api_client.ensure_user(str(interaction.user.id))
            msg_content = message.content or ""
            title = msg_content[:200].strip() if msg_content else ""
            modal = TaskDetailModal(message, default_title=title)
            await interaction.response.send_modal(modal)

        self.bot.tree.add_command(quick_add)
        self.bot.tree.add_command(detail_add)


class QuickAddView(discord.ui.View):
    def __init__(self, task_id: int, owner_discord_id: str):
        super().__init__(timeout=300)
        self.task_id = task_id
        self.owner_discord_id = owner_discord_id

    @discord.ui.button(label="期限を設定", style=discord.ButtonStyle.primary, emoji="📅")
    async def set_due(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(SetDueModal(self.task_id, self.owner_discord_id))

    @discord.ui.button(label="完了", style=discord.ButtonStyle.success, emoji="✅")
    async def complete(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        try:
            await api_client.complete_task(self.owner_discord_id, self.task_id)
            await interaction.followup.send("✅ タスクを完了しました！", ephemeral=True)
            self.stop()
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)


class SetDueModal(discord.ui.Modal, title="期限を設定"):
    due_date = discord.ui.TextInput(label="期限日 (YYYY-MM-DD)", placeholder="2025-12-31", max_length=10)
    due_time = discord.ui.TextInput(
        label="期限時刻 (HH:MM) — 省略で日付のみ", placeholder="17:00", required=False, max_length=5
    )

    def __init__(self, task_id: int, owner_discord_id: str):
        super().__init__()
        self.task_id = task_id
        self.owner_discord_id = owner_discord_id

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        raw_date = self.due_date.value.strip()
        raw_time = self.due_time.value.strip()

        if raw_time:
            due_at = f"{raw_date}T{raw_time}:00+09:00"
            due_is_date_only = False
        else:
            due_at = f"{raw_date}T00:00:00+09:00"
            due_is_date_only = True

        try:
            task = await api_client.update_task(
                self.owner_discord_id, self.task_id, due_at=due_at, due_is_date_only=due_is_date_only
            )
            from utils import parse_due_display
            due_str = parse_due_display(task["due_at"], task["due_is_date_only"])
            await interaction.followup.send(f"📅 期限を **{due_str}** に設定しました！", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"エラー: {e}", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(ContextMenusCog(bot))
