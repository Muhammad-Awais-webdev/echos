"""
cogs/whispers.py — Highlight/whisper notifications.

When a user registers a word as their whisper, they receive a DM any time
that exact word appears (as a whole word) in a guild message, provided they
have permission to read the channel it was sent in.

Commands
--------
  !whisper <word>        — bind a word  (max 25 per user per guild)
  !whispers              — list your bound words
  !whisperremove <word>  — unbind a word
  !whisperclear          — unbind all words

Behaviour
---------
  • The listener ignores messages that are themselves bot commands.
  • Matching is whole-word, case-insensitive.
  • A per-(user, word, channel) cooldown of 60 s prevents DM floods.
  • The author of the triggering message never receives their own DM.
  • Users who cannot read the channel are skipped silently.
"""

import re
import time
import random
from typing import Optional

import discord
from discord.ext import commands

import db as database
from db import (
    get_highlights,
    get_all_highlights,
    add_highlight,
    remove_highlight,
    clear_highlights,
    count_highlights,
)

# ── Constants ─────────────────────────────────────────────────────────────────

MODULE          = "highlights"
COOLDOWN        = 60          # seconds between repeat DMs for the same word/channel
MAX_WHISPERS    = 25

# Decorative emoji used across embeds and replies
FD = "<:FireDrop:1470746393160450052>"
RB = "<a:RedButterflies:1470739935903354952>"
WB = "<a:Whitebutterflies:1470742194984980480>"
WC = "<a:WhiteCrystals:1470738643000889564>"
HS = "<a:HangingStars:1470738099758956747>"
CD = "<a:Candle:1470737591291740293>"
YS = "<a:YellowSparkles:1470737619120947210>"
WS = "<a:WhiteSparkles:1470737647084245106>"

# Flavour text pools for the DM embed
_TITLES     = ["An echo stirred", "An echo was heard", "An echo broke the silence",
               "The silence echoed", "The echo responded", "Echo has awakened"]
_WORD_HEADS = ["Abyssal Signal", "Ember Trace", "Ignited Phrase", "Ashen Murmur",
               "Scorched Trace", "Echo", "Whisper"]
_MSG_HEADS  = ["Lingering Sound", "Fading Trace", "Echo Remnant", "Afterecho",
               "Flare", "Spark Trace", "Hollow Call"]
_CH_HEADS   = ["Point of Echo", "Echo Chamber", "Echo Domain", "Trace of the Echo"]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _whole_word_pattern(word: str) -> re.Pattern:
    """Compile a whole-word, case-insensitive pattern for *word*."""
    return re.compile(
        r'(?<![a-zA-Z0-9])' + re.escape(word) + r'(?![a-zA-Z0-9])',
        re.IGNORECASE,
    )


def _build_dm_embed(message: discord.Message, keyword: str) -> discord.Embed:
    """Build the DM embed notifying a user their whisper was triggered."""
    content = (message.content[:297] + "…") if len(message.content) > 300 else message.content

    embed = discord.Embed(
        title=f"{WC} {random.choice(_TITLES)} {WC}",
        color=discord.Color.from_rgb(208, 208, 208),
        timestamp=message.created_at,
    )
    embed.set_author(name=message.author.display_name)
    embed.set_thumbnail(url=message.author.display_avatar.url)
    embed.add_field(name=f"{FD} {random.choice(_MSG_HEADS)} {FD}",
                    value=f">>> {content}\n\u200b", inline=False)
    embed.add_field(name=f"{CD} The Abyss",
                    value=f"{message.guild.name}\n\u200b", inline=True)
    embed.add_field(name=f"{HS} {random.choice(_CH_HEADS)}",
                    value=f"{message.channel.mention}\n\u200b", inline=True)
    embed.add_field(name=f"{WB} {random.choice(_WORD_HEADS)} {RB}",
                    value=f"**{keyword}**\n\u200b", inline=False)
    embed.add_field(name=f"{YS} Jump to echo",
                    value=f"[Click here]({message.jump_url})", inline=False)
    embed.set_footer(text=f"User ID: {message.author.id}")
    return embed


# ── Cog ───────────────────────────────────────────────────────────────────────

class Whispers(commands.Cog):
    """Keyword highlight notifications delivered via DM."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # { (user_id, word, channel_id) -> last_notified_timestamp }
        self._cooldowns: dict[tuple[int, str, int], float] = {}

    # ── Listener ──────────────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        # Ignore DMs, bots, and our own messages
        if message.author.bot or not message.guild:
            return

        # Never scan command invocations — let the command handler deal with those
        ctx = await self.bot.get_context(message)
        if ctx.valid:
            return

        module_on = await database.is_module_enabled(self.bot.db, message.guild.id, MODULE)
        if not module_on:
            return

        # Load all highlights for this guild once per message
        data: dict[int, list[str]] = await get_all_highlights(self.bot.db, message.guild.id)
        # Exit if no highlights are registered for this guild
        if not data:
            return

        content = message.content
        now     = time.monotonic()

        for user_id, words in data.items():

            # Never notify the person who sent the message
            if user_id == message.author.id:
                continue

            for word in words:
                pattern = _whole_word_pattern(word)
                matched = bool(pattern.search(content))
                if not matched:
                    continue

                # Per-channel cooldown
                key = (user_id, word, message.channel.id)
                elapsed = now - self._cooldowns.get(key, 0.0)
                if elapsed < COOLDOWN:
                    continue

                # Verify the subscriber can actually see this channel
                member = message.guild.get_member(user_id)
                if not member:
                    continue
                can_read = message.channel.permissions_for(member).read_messages
                if not can_read:
                    continue

                # Stamp cooldown before the await to prevent race on rapid messages
                self._cooldowns[key] = now

                user = self.bot.get_user(user_id)
                print(f"[WHISPER]   User from cache: {user}")
                if user is None:
                    print(f"[WHISPER]   Fetching user {user_id} from API…")
                    try:
                        user = await self.bot.fetch_user(user_id)
                        print(f"[WHISPER]   Fetched: {user}")
                    except discord.NotFound:
                        print(f"[WHISPER]   fetch_user NotFound — skipping")
                        continue
                    except Exception as e:
                        print(f"[WHISPER]   fetch_user error: {e!r} — skipping")
                        continue

                try:
                    await user.send(embed=_build_dm_embed(message, word))
                except discord.Forbidden:
                    print(f"[WHISPER]   Failed to send DM to {user} ({user_id}): Forbidden (user has DMs closed)")
                except discord.HTTPException as e:
                    print(f"[WHISPER]   Failed to send DM to {user} ({user_id}): {e}")

    # ── Commands ──────────────────────────────────────────────────────────────

    @commands.command(name="whisper")
    async def whisper(self, ctx: commands.Context, *, word: Optional[str] = None):
        """Bind a word so you are notified whenever it appears in chat."""

        module_on = await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE)
        if not module_on:
            return await ctx.send(f"{WC} Whispers are silenced.", delete_after=5)

        if word is None:
            return await ctx.send(
                f"{WC} **Usage:** `!whisper <word>` · `!whispers` · "
                f"`!whisperremove <word>` · `!whisperclear`",
                delete_after=10,
            )

        word_lower = word.strip().lower()
        if not word_lower:
            return await ctx.send(f"{WC} That doesn't look like a valid word.", delete_after=8)

        total = await count_highlights(self.bot.db, ctx.guild.id, ctx.author.id)
        if total >= MAX_WHISPERS:
            return await ctx.send(
                f"{WC} You've reached the limit of **{MAX_WHISPERS} whispers**.",
                delete_after=8,
            )

        added = await add_highlight(self.bot.db, ctx.guild.id, ctx.author.id, word_lower)
        if not added:
            return await ctx.send(
                f"{WC} `{word_lower}` is already bound to you.", delete_after=8
            )

        await ctx.message.delete(delay=2)
        await ctx.send(
            f"{WC} `{word_lower}` has been bound. {HS} The echo will listen.",
            delete_after=10,
        )

    @commands.command(name="whispers")
    async def whispers_list(self, ctx: commands.Context):
        """List all words currently bound to you."""
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return

        words = await get_highlights(self.bot.db, ctx.guild.id, ctx.author.id)
        if not words:
            return await ctx.send(f"{WC} No whispers are bound to you.", delete_after=8)

        embed = discord.Embed(
            title=f"{WC} Your Echoes {WC}",
            description="\n".join(f"{HS} `{i + 1}.` {w}" for i, w in enumerate(words)),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text=f"{len(words)} / {MAX_WHISPERS} echoes bound")

        await ctx.message.delete(delay=2)
        await ctx.send(embed=embed, delete_after=30)

    @commands.command(name="whisperremove")
    async def whisper_remove(self, ctx: commands.Context, *, word: str):
        """Unbind a word from your whisper list."""
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return

        word_lower = word.strip().lower()
        removed = await remove_highlight(self.bot.db, ctx.guild.id, ctx.author.id, word_lower)
        if not removed:
            return await ctx.send(
                f"{WC} `{word_lower}` is not bound to you.", delete_after=8
            )

        await ctx.message.delete(delay=2)
        await ctx.send(
            f"{WC} `{word_lower}` has been unbound. The echo forgets.", delete_after=8
        )

    @commands.command(name="whisperclear")
    async def whisper_clear(self, ctx: commands.Context):
        """Unbind every word from your whisper list."""
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return

        await clear_highlights(self.bot.db, ctx.guild.id, ctx.author.id)
        await ctx.message.delete(delay=2)
        await ctx.send(
            f"{WC} All whispers unbound. {CD} The echo falls silent.", delete_after=8
        )


# ── Setup ─────────────────────────────────────────────────────────────────────

async def setup(bot: commands.Bot):
    await bot.add_cog(Whispers(bot))
