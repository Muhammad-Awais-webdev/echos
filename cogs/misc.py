"""
cogs/misc.py — Miscellaneous utility commands.

Commands
--------
  !call <@mention> <message>  — Ping a user with a message 10-25 times (owner only)
"""

import random
import asyncio
import discord
from discord.ext import commands
from .economy_utils import owner_only


class Miscellaneous(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="call")
    @owner_only()
    async def call(self, ctx, user: discord.User, *, message: str):
        """
        Ping a user with a message a random number of times (10-25).
        Only bot owners can use this command.
        
        Usage: !call @mention some message
        """
        # Generate a random number between 10 and 25 (inclusive)
        ping_count = random.randint(10, 25)
        
        # Send the message with pings
        for _ in range(ping_count):
            try:
                # Add delay to avoid hitting Discord rate limits
                await asyncio.sleep(0.5)
                await ctx.send(f"{user.mention} {message}")
            except Exception as e:
                await ctx.send(f"Error sending message: {e}", delete_after=5)
                break


async def setup(bot):
    await bot.add_cog(Miscellaneous(bot))
