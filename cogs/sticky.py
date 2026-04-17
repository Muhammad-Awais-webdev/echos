import discord
from discord.ext import commands
import asyncio

MODULE = "sticky"
WC = ""
HS = ""
CD = ""

def owner_only():
    async def predicate(ctx):
        if ctx.author.id in ctx.bot.BOT_OWNERS:
            return True
        if ctx.guild and ctx.author.id == ctx.guild.owner_id:
            return True
        raise commands.CheckFailure("owner_only")
    return commands.check(predicate)

class Anchors(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._last_sticky: dict[int, int] = {}
        self._lock: dict[int, asyncio.Lock] = {}

    def _data_path(self, g):
        return f"data/{g}/sticky.json"

    def _load(self, g):
        return self.bot.load_json(self._data_path(g), {})

    def _save(self, g, d):
        self.bot.save_json(self._data_path(g), d)

    def _get_lock(self, channel_id):
        if channel_id not in self._lock:
            self._lock[channel_id] = asyncio.Lock()
        return self._lock[channel_id]

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if not self.bot.is_module_enabled(message.guild.id, MODULE):
            return

        data = self._load(message.guild.id)
        cid = str(message.channel.id)
        if cid not in data:
            return

        lock = self._get_lock(message.channel.id)
        if lock.locked():
            return

        async with lock:
            await asyncio.sleep(0.5)
            old_id = self._last_sticky.get(message.channel.id)
            if old_id:
                try:
                    old_msg = await message.channel.fetch_message(old_id)
                    await old_msg.delete()
                except Exception:
                    pass

            content = data[cid]["content"]
            try:
                new_msg = await message.channel.send(content)
                self._last_sticky[message.channel.id] = new_msg.id
            except Exception:
                pass

    @commands.command(name="anchor")
    @owner_only()
    async def anchor(self, ctx, *, content: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return await ctx.send(f"{WC} Anchors are silenced.", delete_after=5)

        data = self._load(ctx.guild.id)
        data[str(ctx.channel.id)] = {"content": content}
        self._save(ctx.guild.id, data)

        await ctx.message.delete(delay=1)
        msg = await ctx.channel.send(content)
        self._last_sticky[ctx.channel.id] = msg.id
        await ctx.send(f"{WC} The echo is now anchored. {CD}", delete_after=5)

    @commands.command(name="anchorremove")
    @owner_only()
    async def anchor_remove(self, ctx):
        data = self._load(ctx.guild.id)
        cid = str(ctx.channel.id)
        if cid not in data:
            return await ctx.send(f"{WC} No echo is anchored here.", delete_after=5)

        old_id = self._last_sticky.pop(ctx.channel.id, None)
        if old_id:
            try:
                old_msg = await ctx.channel.fetch_message(old_id)
                await old_msg.delete()
            except Exception:
                pass

        data.pop(cid)
        self._save(ctx.guild.id, data)
        await ctx.send(f"{WC} The anchor has been released. The echo drifts free.", delete_after=5)
        await ctx.message.delete(delay=1)

    @commands.command(name="anchorview")
    @owner_only()
    async def anchor_view(self, ctx):
        data = self._load(ctx.guild.id)
        cid = str(ctx.channel.id)
        if cid not in data:
            return await ctx.send(f"{WC} No echo is anchored here.", delete_after=5)

        await ctx.send(f"**{HS} Current anchor preview:**\n{data[cid]['content']}", delete_after=30)
        await ctx.message.delete(delay=1)

    @anchor.error
    @anchor_remove.error
    @anchor_view.error
    async def anchor_error(self, ctx, error):
        if isinstance(error, commands.CheckFailure):
            await ctx.send(f"{WC} Only the realm's keeper may bind anchors.", delete_after=5)
            await ctx.message.delete(delay=2)

async def setup(bot):
    await bot.add_cog(Anchors(bot))