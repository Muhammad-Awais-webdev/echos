"""Cross-guild Echo leaderboards."""

import discord
from discord.ext import commands

from .economy_utils import CD, FD, WS


MEDALS = ("🥇", "🥈", "🥉")


class GlobalLeaderboards(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def rows(self, order):
        async with self.bot.db.execute(
            f"""
            SELECT user_id, SUM(balance) AS balance, SUM(xp) AS xp,
                   COUNT(DISTINCT guild_id) AS realms
            FROM economy_users
            GROUP BY user_id
            ORDER BY {order} DESC, user_id ASC
            LIMIT 10
            """
        ) as cursor:
            return await cursor.fetchall()

    async def send_board(self, ctx, metric):
        is_xp = metric == "xp"
        rows = await self.rows("xp" if is_xp else "balance")
        lines = []
        for index, row in enumerate(rows):
            prefix = MEDALS[index] if index < len(MEDALS) else f"`{index + 1}.`"
            member = self.bot.get_user(row[0])
            name = discord.utils.escape_markdown(member.display_name) if member else f"<@{row[0]}>"
            value = (
                f"{row[2]:,} XP · {row[3]} realm(s)"
                if is_xp
                else f"{FD} {row[1]:,} Embers · {row[3]} realm(s)"
            )
            lines.append(f"{prefix} **{name}** — {value}")

        title = f"{WS} Global Resonance {WS}" if is_xp else f"{FD} Global Ember Holders {FD}"
        description = "\n".join(lines) or "No souls have entered the global records yet."
        embed = discord.Embed(title=title, description=description, color=0xD0D0D0)
        embed.set_footer(text="Echo remembers every realm where you are heard.")
        await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

    @commands.command(name="leaderboard", aliases=["lb"])
    async def leaderboard(self, ctx, metric: str = "embers"):
        """Show a global leaderboard for Embers or Essence."""
        metric = metric.lower()
        if metric in {"xp", "essence", "experience"}:
            return await self.send_board(ctx, "xp")
        if metric in {"embers", "balance", "money"}:
            return await self.send_board(ctx, "embers")
        await ctx.send(f"{CD} Choose `!leaderboard embers` or `!leaderboard xp`.")


async def setup(bot):
    await bot.add_cog(GlobalLeaderboards(bot))
