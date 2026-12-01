"""AI chat: @bot, trả lời tin nhắn của bot, kênh AI riêng, `.ai`, `.aitest` (admin)."""
from __future__ import annotations

import asyncio

import discord
from discord.ext import commands

from ktt112026.ai.chat import AIChatService
from ktt112026.ai.guards import RateGuard, chunk, sanitize

NO_MENTIONS = discord.AllowedMentions.none()
CLEAR_WORDS = {"xoa", "clear", "reset"}


class AICommands(commands.Cog):
    def __init__(self, bot: commands.Bot, ai: AIChatService) -> None:
        self.bot = bot
        self.ai = ai
        self.guard = RateGuard(ai.cfg.cooldown, ai.cfg.daily_limit)
        self._sem = asyncio.Semaphore(3)  # tối đa 3 câu gọi AI cùng lúc (bảo vệ hạn mức miễn phí)

    # ---------- helpers ----------
    def _prefix(self) -> str:
        return getattr(getattr(self.bot, "settings", None), "command_prefix", ".") or "."

    def _ai_channels(self) -> tuple[int, ...]:
        return tuple(getattr(getattr(self.bot, "settings", None), "ai_channel_ids", ()) or ())

    def _is_admin(self, user_id: int) -> bool:
        return user_id in (getattr(getattr(self.bot, "settings", None), "admin_ids", ()) or ())

    def _strip_mention(self, content: str) -> str:
        uid = self.bot.user.id  # type: ignore[union-attr]
        return content.replace(f"<@{uid}>", "").replace(f"<@!{uid}>", "").strip()

    async def _answer(self, channel: discord.abc.Messageable, user_id: int, text: str) -> list[str] | str:
        """Trả về danh sách đoạn để gửi, hoặc chuỗi (lý do từ chối do cooldown/giới hạn)."""
        denied = self.guard.acquire(user_id)
        if denied:
            return denied
        async with self._sem:
            async with channel.typing():
                reply = await self.ai.chat(str(user_id), text)
        return chunk(sanitize(reply)) or ["..."]

    # ---------- tự trả lời ----------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None or not self.bot.user:
            return
        content = message.content or ""
        if content.startswith(self._prefix()):  # lệnh khác của bot, không phải trò chuyện
            return
        mentioned = self.bot.user in message.mentions
        replied = False
        ref = message.reference
        if ref is not None and isinstance(ref.resolved, discord.Message):
            replied = ref.resolved.author.id == self.bot.user.id
        in_ai_channel = message.channel.id in self._ai_channels()
        if not (mentioned or replied or in_ai_channel):
            return

        text = self._strip_mention(content)
        if not text:
            if mentioned:
                await message.reply("Đạo hữu cần gì?", mention_author=False, allowed_mentions=NO_MENTIONS)
            return
        if text.lower() in CLEAR_WORDS:
            self.ai.clear(str(message.author.id))
            await message.reply("Đã xóa lịch sử chat.", mention_author=False, allowed_mentions=NO_MENTIONS)
            return

        out = await self._answer(message.channel, message.author.id, text)
        if isinstance(out, str):
            if mentioned or replied:  # trong kênh AI thì im lặng khi bị giới hạn để đỡ spam
                await message.reply(out, mention_author=False, allowed_mentions=NO_MENTIONS, delete_after=15)
            return
        await message.reply(out[0], mention_author=False, allowed_mentions=NO_MENTIONS)
        for part in out[1:]:
            await message.channel.send(part, allowed_mentions=NO_MENTIONS)

    # ---------- lệnh ----------
    @commands.command(name="ai", aliases=("chat", "hoi", "ask"))
    async def ai_chat(self, ctx: commands.Context, *, message: str | None = None) -> None:
        """`.ai <câu>` hoặc @bot <câu>. `.ai xoa` xóa lịch sử."""
        if message and message.strip().lower() in CLEAR_WORDS:
            self.ai.clear(str(ctx.author.id))
            await ctx.reply("Đã xóa lịch sử chat của bạn.", mention_author=False)
            return
        if not message:
            await ctx.reply("Gõ `@bot <câu>` hoặc `.ai <câu>` · `.ai xoa` để xóa lịch sử.", mention_author=False)
            return
        out = await self._answer(ctx.channel, ctx.author.id, message)
        if isinstance(out, str):
            await ctx.reply(out, mention_author=False, allowed_mentions=NO_MENTIONS)
            return
        await ctx.reply(out[0], mention_author=False, allowed_mentions=NO_MENTIONS)
        for part in out[1:]:
            await ctx.channel.send(part, allowed_mentions=NO_MENTIONS)

    @commands.command(name="aitest")
    async def ai_test(self, ctx: commands.Context) -> None:
        """Admin: kiểm tra cấu hình AI và gọi thử (không hiện key)."""
        if not self._is_admin(ctx.author.id):
            await ctx.reply("Chỉ admin bot dùng được lệnh này (đặt `KTT_ADMIN_IDS`).", mention_author=False)
            return
        chans = ", ".join(f"<#{c}>" for c in self._ai_channels()) or "chưa đặt (`AI_CHANNEL_IDS`)"
        async with ctx.typing():
            result = await self.ai.diagnose()
        await ctx.reply(
            f"**AI chat**\n{self.ai.status()}\nkênh trò chuyện: {chans}\n\n{result}",
            mention_author=False, allowed_mentions=NO_MENTIONS,
        )


async def setup_ai(bot: commands.Bot, ai: AIChatService) -> None:
    await bot.add_cog(AICommands(bot, ai))
