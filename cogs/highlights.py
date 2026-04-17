import discord
from discord.ext import commands
import random
import time
import re
from typing import Optional

MODULE = "highlights"
COOLDOWN_SECONDS = 60

FD = "<:FireDrop:1470746393160450052>"
RB = "<a:RedButterflies:1470739935903354952>"
WB = "<a:Whitebutterflies:1470742194984980480>"
WC = "<a:WhiteCrystals:1470738643000889564>"
HS = "<a:HangingStars:1470738099758956747>"
CD = "<a:Candle:1470737591291740293>"
YS = "<a:YellowSparkles:1470737619120947210>"
WS = "<a:WhiteSparkles:1470737647084245106>"


class Whispers(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._cooldown: dict[tuple, float] = {}

    def _data_path(self, guild_id): return f"data/{guild_id}/highlights.json"
    def _load(self, guild_id):      return self.bot.load_json(self._data_path(guild_id), {})
    def _save(self, guild_id, d):   self.bot.save_json(self._data_path(guild_id), d)

    def _build_embed(self, message: discord.Message, keyword: str) -> discord.Embed:
        titles = [
            "An echo stirred", "An echo was heard",
            "An echo broke the silence", "The silence echoed",
            "The echo responded", "Echo has awakened",
        ]
        word_titles = ["Abyssal Signal", "Ember Trace", "Ignited Phrase", "Ashen Murmur", "Scorched Trace", "Echo", "Whisper"]
        msg_titles  = ["Lingering Sound", "Fading Trace", "Echo Remnant", "Afterecho", "Flare", "Spark Trace", "Hollow Call"]
        ch_titles   = ["Point of Echo", "Echo Chamber", "Echo Domain", "Trace of the Echo"]

        content = message.content[:297] + "..." if len(message.content) > 300 else message.content

        embed = discord.Embed(
            title=f"{WC} {random.choice(titles)} {WC}",
            color=discord.Color.from_rgb(208, 208, 208),
            timestamp=message.created_at,
        )
        embed.set_thumbnail(url=message.author.display_avatar.url)
        embed.add_field(name=f"{FD} {random.choice(msg_titles)} {FD}", value=f">>> {content}\n\u200b",             inline=False)
        embed.add_field(name=f"{CD} The Abyss",                        value=f"{message.guild.name}\n\u200b",       inline=True)
        embed.add_field(name=f"{HS} {random.choice(ch_titles)}",       value=f"{message.channel.mention}\n\u200b",  inline=True)
        embed.add_field(name=f"{WB} {random.choice(word_titles)} {RB}", value=f"**{keyword}**\n\u200b",             inline=False)
        embed.add_field(name=f"{YS} Jump to echo",                     value=f"[Click here]({message.jump_url})",  inline=False)
        embed.set_author(name=message.author.display_name)
        embed.set_footer(text=f"User ID: {message.author.id}")
        return embed

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if not self.bot.is_module_enabled(message.guild.id, MODULE):
            return
        data = self._load(message.guild.id)
        if not data:
            return
        content_lower = message.content.lower()
        now = time.time()
        for uid_str, words in data.items():
            uid = int(uid_str)
            if uid == message.author.id:
                continue
            for word in words:
                pattern = r'(?<![a-zA-Z0-9])' + re.escape(word.lower()) + r'(?![a-zA-Z0-9])'
                if not re.search(pattern, content_lower):
                    continue
                key = (uid, word.lower(), message.channel.id)
                if now - self._cooldown.get(key, 0) < COOLDOWN_SECONDS:
                    continue
                self._cooldown[key] = now
                member = message.guild.get_member(uid)
                if not member or not message.channel.permissions_for(member).read_messages:
                    continue
                user = self.bot.get_user(uid)
                if user is None:
                    try:
                        user = await self.bot.fetch_user(uid)
                    except Exception:
                        continue
                try:
                    await user.send(embed=self._build_embed(message, word))
                except discord.Forbidden:
                    pass

    @commands.command(name="whisper")
    async def whisper(self, ctx, *, word: Optional[str] = None):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return await ctx.send(f"{WC} Whispers are silenced.", delete_after=5)
        if word is None:
            return await ctx.send(
                f"{WC} Usage: `!whisper <word>` · `!whispers` · `!whisperremove <word>` · `!whisperclear`",
                delete_after=10
            )
        data = self._load(ctx.guild.id)
        uid  = str(ctx.author.id)
        words = data.get(uid, [])
        word_lower = word.lower()
        if len(words) >= 25:
            return await ctx.send(f"{WC} You have reached the limit of **25 whispers**.", delete_after=8)
        if word_lower in words:
            return await ctx.send(f"{WC} `{word_lower}` is already bound to you.", delete_after=8)
        words.append(word_lower)
        data[uid] = words
        self._save(ctx.guild.id, data)
        await ctx.send(f"{WC} `{word_lower}` has been bound. {HS} The echo will listen.", delete_after=10)
        await ctx.message.delete(delay=2)

    @commands.command(name="whispers")
    async def whispers_list(self, ctx):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        data  = self._load(ctx.guild.id)
        words = data.get(str(ctx.author.id), [])
        if not words:
            return await ctx.send(f"{WC} No whispers are bound to you.", delete_after=8)
        embed = discord.Embed(
            title=f"{WC} Your Echoes {WC}",
            description="\n".join(f"{HS} `{i+1}.` {w}" for i, w in enumerate(words)),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text=f"{len(words)} / 25 echoes bound")
        await ctx.send(embed=embed, delete_after=30)
        await ctx.message.delete(delay=2)

    @commands.command(name="whisperremove")
    async def whisper_remove(self, ctx, *, word: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        data = self._load(ctx.guild.id)
        uid  = str(ctx.author.id)
        words = data.get(uid, [])
        word_lower = word.lower()
        if word_lower not in words:
            return await ctx.send(f"{WC} `{word_lower}` is not bound to you.", delete_after=8)
        words.remove(word_lower)
        data[uid] = words
        self._save(ctx.guild.id, data)
        await ctx.send(f"{WC} `{word_lower}` has been unbound. The echo forgets.", delete_after=8)
        await ctx.message.delete(delay=2)

    @commands.command(name="whisperclear")
    async def whisper_clear(self, ctx):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        data = self._load(ctx.guild.id)
        data.pop(str(ctx.author.id), None)
        self._save(ctx.guild.id, data)
        await ctx.send(f"{WC} All whispers unbound. {CD} The echo falls silent.", delete_after=8)
        await ctx.message.delete(delay=2)


async def setup(bot):
    await bot.add_cog(Whispers(bot))