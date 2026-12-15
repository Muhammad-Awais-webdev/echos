import logging

import discord
from discord.ext import commands

import db
from .economy_utils import CD, FD, HS, RB, WB, WC

logger = logging.getLogger(__name__)

RELEASE = "echo-update-2026-12"
ANNOUNCEMENT = f"""## {RB} Echo Update

{WC} **Ember Vault**
Gather 2–5 players with `!heist`. Work through five symbol puzzles and vote to cash out or go deeper. Payouts range from 100,000 to 3,000,000 Embers per eligible player. See `!help heist` for a walkthrough.

{HS} **Arcade**
Challenge a friend with `!ttt`, `!connect4`, or `!rps`. Try `!words rush`, `!words longest`, or `!words survival`. Type Longest Word entries in chat, watch the live Survival countdown, and play with a much larger set of letter combinations.

{WB} **Shop and familiars**
Browse illustrated boosts and eggs with `!shop`. Use `!bind` to buy and `!hatch` to open eggs. `!inventory` shows what you own and what you're missing. `!pets` shows familiar portraits and highlights the one you have equipped.

{FD} **Rankings and wagers**
See global rankings with `!leaderboard embers` or `!leaderboard xp`. Wagers are capped at 50,000 Embers per player.

{CD} **A little kindness**
`!wholesome` has 79 rotating prompts. Use **Another idea** for a different one.

Use `!help` for the command guide. Server admins can manage settings with `!conduit`.

**I'd love your feedback.** Tell me what you enjoyed, what felt confusing, and what you'd change. I'm especially curious how the heist difficulty, shop prices, and pet buffs feel. If something breaks, send me the command you ran and what Echo did. A screenshot helps if you have one."""


class ReleaseAnnouncements(commands.Cog):
    @commands.Cog.listener()
    async def on_command_completion(self, ctx):
        if ctx.guild is None or ctx.author.bot:
            return

        conn = ctx.bot.db
        guild_id = ctx.guild.id
        channels = await db.get_allowed_channels(conn, guild_id)
        if channels and ctx.channel.id not in channels:
            return

        if not await db.claim_announcement(conn, guild_id, RELEASE):
            return
        try:
            await ctx.channel.send(ANNOUNCEMENT, allowed_mentions=discord.AllowedMentions.none())
        except (discord.Forbidden, discord.NotFound):
            # Discord definitively rejected this send. A later command may try another channel.
            await db.release_announcement(conn, guild_id, RELEASE)
            logger.info("Echo announcement rejected in channel %s", ctx.channel.id)
        except (discord.HTTPException, OSError, TimeoutError):
            # Delivery may have succeeded before the error. Keep the claim to avoid a duplicate.
            logger.exception("Echo announcement delivery uncertain for server %s", guild_id)


async def setup(bot):
    await bot.add_cog(ReleaseAnnouncements())
