import discord
from discord.ext import commands
import random
import time
from typing import Optional

import db as database
from .economy_utils import (
    MODULE, LEVEL_UP_BONUS, XP_PER_MSG_MIN, XP_PER_MSG_MAX, XP_COOLDOWN,
    BOOST_MULTIPLIER, XP_MIN_LENGTH,
    FD, WB, WC, HS, CD, YS, WS, RB,
    phase_label, xp_for_level, level_from_xp, progress_bar, is_boosted,
    guild_admin_only,
)


class EssenceXP(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._xp_cooldown: dict[int, float] = {}

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if not await database.is_module_enabled(self.bot.db, message.guild.id, MODULE):
            return

        xp_roles = await database.get_xp_roles(self.bot.db, message.guild.id)
        if xp_roles:
            member_role_ids = {r.id for r in message.author.roles}
            if not (member_role_ids & set(xp_roles)):
                return

        if len(message.content) < XP_MIN_LENGTH:
            return

        uid = message.author.id
        now = time.time()
        if now - self._xp_cooldown.get(uid, 0) < XP_COOLDOWN:
            return
        self._xp_cooldown[uid] = now

        user      = await database.get_user(self.bot.db, message.guild.id, uid)
        old_level = level_from_xp(user["xp"])
        xp_gain   = random.randint(XP_PER_MSG_MIN, XP_PER_MSG_MAX)
        if is_boosted(user):
            xp_gain *= BOOST_MULTIPLIER
        user["xp"]      += xp_gain
        user["messages"] = user.get("messages", 0) + 1
        new_level = level_from_xp(user["xp"])

        if new_level > old_level:
            bonus           = LEVEL_UP_BONUS * new_level
            user["balance"] = user.get("balance", 0) + bonus
            await database.save_user(self.bot.db, user)
            embed = discord.Embed(
                title=f"{WS} Phase Ascended {WS}",
                description=(
                    f"{WC} **{message.author.display_name}** ascended to **{phase_label(new_level)}** {WC}\n\n"
                    f"{FD} **{bonus} Embers** gathered {FD}\n\n"
                    "Your presence deepens. The echo grows stronger."
                ),
                color=discord.Color.from_rgb(208, 208, 208),
            )
            embed.set_thumbnail(url=message.author.display_avatar.url)
            embed.set_footer(text="Echo listens. Echo remembers.")
            try:
                await message.channel.send(embed=embed, delete_after=15)
            except Exception:
                pass
        else:
            await database.save_user(self.bot.db, user)

    @commands.command(name="presence")
    async def presence(self, ctx, member: Optional[discord.Member] = None):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        target  = member or ctx.author
        user    = await database.get_user(self.bot.db, ctx.guild.id, target.id)
        level   = level_from_xp(user["xp"])
        cur_xp  = user["xp"] - xp_for_level(level)
        needed  = xp_for_level(level + 1) - xp_for_level(level)
        bar     = progress_bar(cur_xp, needed)
        all_u   = await database.get_all_users(self.bot.db, ctx.guild.id)
        rank    = next((i + 1 for i, u in enumerate(all_u) if u["user_id"] == target.id), "?")
        boosted = is_boosted(user)
        inv     = await database.get_inventory(self.bot.db, ctx.guild.id, target.id)

        embed = discord.Embed(
            title=f"{HS} Presence: {target.display_name} {HS}",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.add_field(name=f"{WC} Current Phase",          value=phase_label(level),           inline=True)
        embed.add_field(name=f"{YS} Standing",               value=f"#{rank}",                   inline=True)
        embed.add_field(name=f"{FD} Wallet",                 value=f"{user['balance']:,}",        inline=True)
        embed.add_field(name=f"{WS} Essence Flow — {cur_xp:,} / {needed:,}", value=bar,          inline=False)
        embed.add_field(name=f"{WB} Echoes Spoken",          value=f"{user['messages']:,}",       inline=True)
        embed.add_field(name=f"{RB} Relics Bound",           value=str(len(inv)),                 inline=True)
        if boosted:
            rem  = int(user.get("boost_until", 0) - time.time())
            h, m = rem // 3600, (rem % 3600) // 60
            embed.add_field(name=f"{YS} Essence Boost", value=f"Active — {h}h {m}m remaining",   inline=False)
        embed.add_field(name=f"{CD} Total Essence Gathered", value=f"{user['xp']:,}",             inline=False)
        embed.set_footer(text="Echo listens.")
        await ctx.send(embed=embed)

    @commands.command(name="hierarchy")
    async def hierarchy(self, ctx, scope: str = ""):
        if scope.lower() == "global":
            return await self.bot.get_cog("GlobalLeaderboards").send_board(ctx, "xp")
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        all_u   = await database.get_all_users(self.bot.db, ctx.guild.id)
        top     = all_u[:10]
        medals  = ["🥇", "🥈", "🥉"]
        lines   = []
        for i, udata in enumerate(top):
            m    = ctx.guild.get_member(udata["user_id"])
            name = m.display_name if m else "Unknown Soul"
            lvl  = level_from_xp(udata["xp"])
            pre  = medals[i] if i < 3 else f"`{i+1}.`"
            lines.append(f"{pre} **{name}** — {phase_label(lvl)} ({udata['xp']:,} Essence)")
        embed = discord.Embed(
            title=f"{WS} Resonance Hierarchy {WS}",
            description="\n".join(lines) or "The echo has not yet been heard.",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Echo remembers those who rise.")
        await ctx.send(embed=embed)

    @commands.command(name="xprole")
    @guild_admin_only()
    async def xp_role(self, ctx, action: str, role: Optional[discord.Role] = None):
        action = action.lower()
        if action == "add":
            if role is None:
                return await ctx.send("✦ Usage: `!xprole add @role`")
            roles = await database.get_xp_roles(self.bot.db, ctx.guild.id)
            if role.id in roles:
                return await ctx.send(f"{WC} {role.mention} already gathers essence.", delete_after=5)
            await database.add_xp_role(self.bot.db, ctx.guild.id, role.id)
            await ctx.send(f"{YS} {role.mention} may now gather essence. {WS}", delete_after=8)
        elif action == "remove":
            if role is None:
                return await ctx.send("✦ Usage: `!xprole remove @role`")
            removed = await database.remove_xp_role(self.bot.db, ctx.guild.id, role.id)
            if not removed:
                return await ctx.send(f"{WC} {role.mention} is not in the list.", delete_after=5)
            await ctx.send(f"{CD} {role.mention} may no longer gather essence.", delete_after=8)
        elif action == "clear":
            await database.clear_xp_roles(self.bot.db, ctx.guild.id)
            await ctx.send(f"{WC} All restrictions cleared. All souls may gather essence.", delete_after=8)
        else:
            return await ctx.send("✦ Usage: `!xprole add/remove/clear @role`", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="xproles")
    @guild_admin_only()
    async def xp_roles_list(self, ctx):
        roles = await database.get_xp_roles(self.bot.db, ctx.guild.id)
        embed = discord.Embed(
            title=f"{YS} Essence Vessels {YS}",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        if not roles:
            embed.description = "No restrictions active — all souls may gather essence."
        else:
            mentions = []
            for rid in roles:
                r = ctx.guild.get_role(rid)
                mentions.append(r.mention if r else f"`{rid}` (dissolved)")
            embed.description = "\n".join(mentions)
        embed.set_footer(text="Only those who bear these vessels earn XP and Embers from messages.")
        await ctx.send(embed=embed, delete_after=30)
        await ctx.message.delete(delay=1)


async def setup(bot):
    await bot.add_cog(EssenceXP(bot))
