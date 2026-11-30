"""AI chat commands + mention replies."""
from __future__ import annotations

import discord
from discord.ext import commands

from ktt112026.ai.chat import AIChatService


class AICommands(commands.Cog):
    def __init__(self, bot: commands.Bot, ai: AIChatService) -> None:
        self.bot = bot
        self.ai = ai

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot:
            return
        if not self.bot.user:
            return
        # Reply when mentioned
        if self.bot.user not in message.mentions:
            return
        # Strip the mention from content
        content = message.content
        content = content.replace(f"<@{self.bot.user.id}>", "")
        content = content.replace(f"<@!{self.bot.user.id}>", "")
        content = content.strip()
        if not content:
            await message.reply("Đạo hữu cần gì?", mention_author=False)
            return
        if content.lower() in {"xoa", "clear", "reset"}:
            self.ai.clear(str(message.author.id))
            await message.reply("Đã xóa lịch sử chat.", mention_author=False)
            return

        async with message.channel.typing():
            reply = await self.ai.chat(str(message.author.id), content)
        if len(reply) > 1900:
            reply = reply[:1900] + "…"
        await message.reply(reply, mention_author=False)


    @commands.command(name="tinhcach", aliases=("tc", "persona"))
    async def tinhcach(self, ctx: commands.Context, key: str | None = None) -> None:
        """Đổi tính cách AI. `.tinhcach` xem danh sách · `.tinhcach dao` chọn."""
        if not key:
            current = self.ai.get_persona(str(ctx.author.id))
            names = ", ".join(self.ai.list_personas())
            await ctx.reply(
                f"Tính cách hiện tại: **{current}**\n"
                f"Có sẵn: `{names}`\n"
                f"Đổi: `.tinhcach <tên>`",
                mention_author=False,
            )
            return
        if self.ai.set_persona(str(ctx.author.id), key):
            await ctx.reply(f"Đã đổi tính cách thành **{key.lower()}**.", mention_author=False)
        else:
            await ctx.reply("Không có tính cách đó. Gõ `.tinhcach` để xem.", mention_author=False)

    @commands.command(name="ai", aliases=("chat", "hoi", "ask"))
    async def ai_chat(self, ctx: commands.Context, *, message: str | None = None) -> None:
        """`.ai <câu>` hoặc @bot <câu>. `.ai xoa` xóa lịch sử."""
        if not message or message.strip().lower() in {"xoa", "clear", "reset"}:
            if message and message.strip().lower() in {"xoa", "clear", "reset"}:
                self.ai.clear(str(ctx.author.id))
                await ctx.reply("Đã xóa lịch sử chat của bạn.", mention_author=False)
                return
            await ctx.reply("Gõ `@bot <câu>` hoặc `.ai <câu>` · `.ai xoa` để xóa lịch sử.", mention_author=False)
            return

        async with ctx.typing():
            reply = await self.ai.chat(str(ctx.author.id), message)
        if len(reply) > 1900:
            reply = reply[:1900] + "…"
        await ctx.reply(reply, mention_author=False)


async def setup_ai(bot: commands.Bot, ai: AIChatService) -> None:
    await bot.add_cog(AICommands(bot, ai))
