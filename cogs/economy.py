import discord
from discord.ext import commands
import random
import time
from typing import Optional

from .economy_utils import (
    MODULE, LEVEL_UP_BONUS, XP_PER_MSG_MIN, XP_PER_MSG_MAX, XP_COOLDOWN,
    BOOST_MULTIPLIER, XP_MIN_LENGTH, DAILY_MIN, DAILY_MAX, WORK_MIN, WORK_MAX,
    WORK_COOLDOWN, ROB_COOLDOWN, ROB_SUCCESS_CHANCE, ROB_STEAL_MIN,
    ROB_STEAL_MAX, ROB_FAIL_PENALTY,
    FD, RB, WB, WC, HS, CD, YS, WS,
    phase_label, xp_for_level, level_from_xp, progress_bar,
    WORK_LINES, owner_only, EconomyData, parse_amount
)
PROTECTED_USERS = {
        713421146896203859,
        952049826089037894,
    }

class Essence(commands.Cog, EconomyData):
    def __init__(self, bot):
        commands.Cog.__init__(self)
        EconomyData.__init__(self, bot)
        self.bot = bot
        self._xp_cooldown: dict[int, float] = {}

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if not self.bot.is_module_enabled(message.guild.id, MODULE):
            return

        xp_roles = self._load_xp_roles(message.guild.id)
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

        user      = self._get_user(message.guild.id, uid)
        old_level = level_from_xp(user["xp"])
        xp_gain   = random.randint(XP_PER_MSG_MIN, XP_PER_MSG_MAX)
        if self._is_boosted(user):
            xp_gain *= BOOST_MULTIPLIER
        user["xp"]      += xp_gain
        user["messages"] = user.get("messages", 0) + 1
        new_level = level_from_xp(user["xp"])

        if new_level > old_level:
            bonus           = LEVEL_UP_BONUS * new_level
            user["balance"] = user.get("balance", 0) + bonus
            self._save_user(message.guild.id, uid, user)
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
            self._save_user(message.guild.id, uid, user)

    @commands.command(name="presence")
    async def presence(self, ctx, member: Optional[discord.Member] = None):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        target  = member or ctx.author
        user    = self._get_user(ctx.guild.id, target.id)
        level   = level_from_xp(user["xp"])
        cur_xp  = user["xp"] - xp_for_level(level)
        needed  = xp_for_level(level + 1) - xp_for_level(level)
        bar     = progress_bar(cur_xp, needed)
        all_u   = self._load_users(ctx.guild.id)
        srt     = sorted(all_u.items(), key=lambda x: x[1].get("xp", 0), reverse=True)
        rank    = next((i + 1 for i, (uid, _) in enumerate(srt) if uid == str(target.id)), "?")
        boosted = self._is_boosted(user)

        embed = discord.Embed(
            title=f"{HS} Presence: {target.display_name} {HS}",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.add_field(name=f"{WC} Current Phase",          value=phase_label(level),                 inline=True)
        embed.add_field(name=f"{YS} Standing",               value=f"#{rank}",                         inline=True)
        embed.add_field(name=f"{FD} Wallet",                 value=f"{user.get('balance',0):,}",       inline=True)
        embed.add_field(name=f"{WS} Essence Flow — {cur_xp:,} / {needed:,}", value=bar,               inline=False)
        embed.add_field(name=f"{WB} Echoes Spoken",          value=f"{user.get('messages',0):,}",      inline=True)
        embed.add_field(name=f"{RB} Relics Bound",           value=f"{len(user.get('inventory',[]))}", inline=True)
        if boosted:
            rem  = int(user.get("boost_until", 0) - time.time())
            h, m = rem // 3600, (rem % 3600) // 60
            embed.add_field(name=f"{YS} Essence Boost", value=f"Active — {h}h {m}m remaining", inline=False)
        embed.add_field(name=f"{CD} Total Essence Gathered", value=f"{user['xp']:,}",                 inline=False)
        embed.set_footer(text="Echo listens.")
        await ctx.send(embed=embed)

    @commands.command(name="hierarchy")
    async def hierarchy(self, ctx):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        all_u   = self._load_users(ctx.guild.id)
        sorted_ = sorted(all_u.items(), key=lambda x: x[1].get("xp", 0), reverse=True)[:10]
        medals  = ["🥇", "🥈", "🥉"]
        lines   = []
        for i, (uid, udata) in enumerate(sorted_):
            m    = ctx.guild.get_member(int(uid))
            name = m.display_name if m else "Unknown Soul"
            lvl  = level_from_xp(udata.get("xp", 0))
            pre  = medals[i] if i < 3 else f"`{i+1}.`"
            lines.append(f"{pre} **{name}** — {phase_label(lvl)} ({udata.get('xp',0):,} Essence)")
        embed = discord.Embed(
            title=f"{WS} Resonance Hierarchy {WS}",
            description="\n".join(lines) or "The echo has not yet been heard.",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Echo remembers those who rise.")
        await ctx.send(embed=embed)

    @commands.command(name="richest")
    async def richest(self, ctx):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        all_u   = self._load_users(ctx.guild.id)
        sorted_ = sorted(all_u.items(), key=lambda x: x[1].get("balance", 0), reverse=True)[:10]
        medals  = ["🥇", "🥈", "🥉"]
        lines   = []
        for i, (uid, udata) in enumerate(sorted_):
            m    = ctx.guild.get_member(int(uid))
            name = m.display_name if m else "Unknown Soul"
            pre  = medals[i] if i < 3 else f"`{i+1}.`"
            lines.append(f"{pre} **{name}** — {FD} {udata.get('balance',0):,}")
        embed = discord.Embed(
            title=f"{FD} Ember Holders {FD}",
            description="\n".join(lines) or "No embers have been gathered.",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Echo remembers those who hold.")
        await ctx.send(embed=embed)

    @commands.command(name="gather")
    async def gather(self, ctx):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        user = self._get_user(ctx.guild.id, ctx.author.id)
        now  = time.time()
        if now - user.get("daily_last", 0) < 86400:
            rem  = 86400 - (now - user.get("daily_last", 0))
            h, m = int(rem // 3600), int((rem % 3600) // 60)
            return await ctx.send(f"{WC} The echo is still gathering. Return in **{h}h {m}m**.")
        amount             = random.randint(DAILY_MIN, DAILY_MAX)
        user["balance"]    = user.get("balance", 0) + amount
        user["daily_last"] = now
        self._save_user(ctx.guild.id, ctx.author.id, user)
        embed = discord.Embed(
            title=f"{FD} Embers Answered {FD}",
            description=(
                f"{YS} **{amount} Embers** gathered {YS}\n\n"
                f"Wallet: **{user['balance']:,}**\n\n"
                f"Return tomorrow for more."
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="The echo rewards presence.")
        await ctx.send(embed=embed)

    @commands.command(name="invoke")
    async def invoke_work(self, ctx):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        user = self._get_user(ctx.guild.id, ctx.author.id)
        now  = time.time()
        if now - user.get("work_last", 0) < WORK_COOLDOWN:
            rem = WORK_COOLDOWN - (now - user.get("work_last", 0))
            m   = int(rem // 60)
            return await ctx.send(f"{WC} The echo is weary. Invoke again in **{m}m**.")
        amount            = random.randint(WORK_MIN, WORK_MAX)
        user["balance"]   = user.get("balance", 0) + amount
        user["work_last"] = now
        self._save_user(ctx.guild.id, ctx.author.id, user)
        line, footer = random.choice(WORK_LINES)
        embed = discord.Embed(
            title=f"{WS} The Echo Answered {WS}",
            description=line.format(n=amount) + f"\n\nWallet: **{user['balance']:,}**",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text=footer)
        await ctx.send(embed=embed)

    @commands.command(name="bal")
    async def embers(self, ctx, member: Optional[discord.Member] = None):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        target = member or ctx.author
        user   = self._get_user(ctx.guild.id, target.id)
        await ctx.send(
            f"{FD} **{target.display_name}** — Wallet: **{user.get('balance', 0):,}** | "
            f"Bank: **{user.get('bank_balance', 0):,}** Embers"
        )

    @commands.command(name="pay")
    async def pay(self, ctx, member: discord.Member, amount: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        if member.bot or member == ctx.author:
            return await ctx.send("✦ Invalid offering.")
        amt, err = parse_amount(amount)
        if err:
            return await ctx.send(err)
        if amt <= 0:
            return await ctx.send("✦ Invalid offering.")
        sender = self._get_user(ctx.guild.id, ctx.author.id)
        if sender.get("balance", 0) < amt:
            return await ctx.send(f"✦ Not enough Embers in your wallet. You hold **{sender.get('balance',0):,}**.")
        receiver = self._get_user(ctx.guild.id, member.id)
        sender["balance"]   -= amt
        receiver["balance"]  = receiver.get("balance", 0) + amt
        self._save_user(ctx.guild.id, ctx.author.id, sender)
        self._save_user(ctx.guild.id, member.id, receiver)
        await ctx.send(f"{FD} **{ctx.author.display_name}** offered **{amt:,} Embers** to **{member.display_name}**. {RB}")

    @commands.command(name="deposit", aliases=["dep"])
    async def deposit(self, ctx, amount: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        user = self._get_user(ctx.guild.id, ctx.author.id)
        wallet = user.get("balance", 0)
        if amount.lower() == "all":
            amt = wallet
        else:
            amt, err = parse_amount(amount)
            if err:
                return await ctx.send(err)
        if amt <= 0:
            return await ctx.send("✦ Must deposit more than 0.")
        if wallet < amt:
            return await ctx.send(f"✦ Not enough in your wallet. You hold **{wallet:,}**.")
        user["balance"]      = wallet - amt
        user["bank_balance"] = user.get("bank_balance", 0) + amt
        self._save_user(ctx.guild.id, ctx.author.id, user)
        embed = discord.Embed(
            title=f"{WC} Embers Secured {WC}",
            description=(
                f"{FD} Deposited **{amt:,} Embers** into the vault.\n\n"
                f"Wallet: **{user['balance']:,}** | Bank: **{user['bank_balance']:,}**"
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="The echo guards what you store.")
        await ctx.send(embed=embed)

    @commands.command(name="withdraw", aliases=["with"])
    async def withdraw(self, ctx, amount: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        user = self._get_user(ctx.guild.id, ctx.author.id)
        bank = user.get("bank_balance", 0)
        if amount.lower() == "all":
            amt = bank
        else:
            amt, err = parse_amount(amount)
            if err:
                return await ctx.send(err)
        if amt <= 0:
            return await ctx.send("✦ Must withdraw more than 0.")
        if bank < amt:
            return await ctx.send(f"✦ Not enough in the vault. You have **{bank:,}** banked.")
        user["bank_balance"] = bank - amt
        user["balance"]      = user.get("balance", 0) + amt
        self._save_user(ctx.guild.id, ctx.author.id, user)
        embed = discord.Embed(
            title=f"{FD} Embers Released {FD}",
            description=(
                f"{WC} Withdrew **{amt:,} Embers** from the vault.\n\n"
                f"Wallet: **{user['balance']:,}** | Bank: **{user['bank_balance']:,}**"
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="The echo releases what you reclaim.")
        await ctx.send(embed=embed)

    @commands.command(name="bank")
    async def bank(self, ctx, member: Optional[discord.Member] = None):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        target = member or ctx.author
        user   = self._get_user(ctx.guild.id, target.id)
        embed  = discord.Embed(
            title=f"{WC} Ember Vault — {target.display_name} {WC}",
            description=(
                f"{FD} **Wallet:** {user.get('balance', 0):,} Embers\n"
                f"{WS} **Vault:** {user.get('bank_balance', 0):,} Embers\n\n"
                f"**Total:** {user.get('balance', 0) + user.get('bank_balance', 0):,} Embers"
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Banked embers cannot be stolen. The vault holds.")
        await ctx.send(embed=embed)
    

    @commands.command(name="rob")
    async def rob(self, ctx, member: discord.Member):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        if member.bot or member == ctx.author:
            return await ctx.send("✦ You cannot rob this soul.")

        robber = self._get_user(ctx.guild.id, ctx.author.id)
        victim = self._get_user(ctx.guild.id, member.id)
        now    = time.time()

        if now - robber.get("rob_last", 0) < ROB_COOLDOWN:
            rem = ROB_COOLDOWN - (now - robber.get("rob_last", 0))
            m   = int(rem // 60)
            return await ctx.send(f"{WC} The echo watches. Lay low for **{m}m** before striking again.")

        victim_wallet = victim.get("balance", 0)
        if victim_wallet < 50:
            return await ctx.send(f"{CD} **{member.display_name}** keeps nothing in their wallet. The echo spares the cautious.")

        robber["rob_last"] = now  # cooldown only burns on a real attempt

        if member.id in PROTECTED_USERS:
            penalty = max(1, int(robber.get("balance", 0) * ROB_FAIL_PENALTY))
            penalty = min(penalty, robber.get("balance", 0))
            robber["balance"] = max(0, robber.get("balance", 0) - penalty)
            self._save_user(ctx.guild.id, ctx.author.id, robber)
            embed = discord.Embed(
                title=f"{CD} The Shadows Betrayed You {CD}",
                description=(
                    f"{WC} You were caught in the act. **{member.display_name}** turned the echo against you.\n"
                    f"You lost **{penalty:,} Embers** as punishment. {CD}\n\n"
                    f"Your wallet: **{robber['balance']:,}**"
                ),
                color=discord.Color.from_rgb(208, 208, 208),
            )
            embed.set_footer(text="The echo remembers the foolish.")
            return await ctx.send(embed=embed)

        if random.random() < ROB_SUCCESS_CHANCE:
            pct    = random.uniform(ROB_STEAL_MIN, ROB_STEAL_MAX)
            stolen = max(1, int(victim_wallet * pct))
            robber["balance"] = robber.get("balance", 0) + stolen
            victim["balance"] = max(0, victim_wallet - stolen)
            self._save_user(ctx.guild.id, ctx.author.id, robber)
            self._save_user(ctx.guild.id, member.id, victim)
            embed = discord.Embed(
                title=f"{FD} The Shadows Delivered {FD}",
                description=(
                    f"{WC} You slipped into the dark and seized **{stolen:,} Embers**\n"
                    f"from **{member.display_name}**'s wallet. {RB}\n\n"
                    f"Your wallet: **{robber['balance']:,}**"
                ),
                color=discord.Color.from_rgb(208, 208, 208),
            )
            embed.set_footer(text="The echo does not judge. It only watches.")
        else:
            penalty = max(1, int(robber.get("balance", 0) * ROB_FAIL_PENALTY))
            penalty = min(penalty, robber.get("balance", 0))
            robber["balance"] = max(0, robber.get("balance", 0) - penalty)
            self._save_user(ctx.guild.id, ctx.author.id, robber)
            embed = discord.Embed(
                title=f"{CD} The Shadows Betrayed You {CD}",
                description=(
                    f"{WC} You were caught in the act. **{member.display_name}** turned the echo against you.\n"
                    f"You lost **{penalty:,} Embers** as punishment. {CD}\n\n"
                    f"Your wallet: **{robber['balance']:,}**"
                ),
                color=discord.Color.from_rgb(208, 208, 208),
            )
            embed.set_footer(text="The echo remembers the foolish.")

        await ctx.send(embed=embed)

    @commands.command(name="resetrobcd", aliases=["rr", "rrcd"])
    @owner_only()
    async def reset_rob_cd(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        user = self._get_user(ctx.guild.id, member.id)
        user["rob_last"] = 0
        self._save_user(ctx.guild.id, member.id, user)
        await ctx.send(f"{FD} Cooldown reset for **{member.display_name}**.")

    @commands.command(name="giveembers", aliases=["gae", "ge"])
    @owner_only()
    async def give_embers(self, ctx, member: discord.Member, amount: str):
        amt, err = parse_amount(amount)
        if err:
            return await ctx.send(err)
        user = self._get_user(ctx.guild.id, member.id)
        user["balance"] = user.get("balance", 0) + amt
        self._save_user(ctx.guild.id, member.id, user)
        await ctx.send(f"{FD} Granted **{amt:,} Embers** to **{member.display_name}**.")

    @commands.command(name="setphase")
    @owner_only()
    async def set_phase(self, ctx, member: discord.Member, level: int):
        if level < 0:
            return await ctx.send("✦ Phase must be 0 or higher.")
        user       = self._get_user(ctx.guild.id, member.id)
        user["xp"] = xp_for_level(level)
        self._save_user(ctx.guild.id, member.id, user)
        await ctx.send(f"{WC} Set **{member.display_name}** to **{phase_label(level)}**.")

    @commands.command(name="xprole")
    @owner_only()
    async def xp_role(self, ctx, action: str, role: Optional[discord.Role] = None):
        roles  = self._load_xp_roles(ctx.guild.id)
        action = action.lower()
        if action == "add":
            if role is None:
                return await ctx.send("✦ Usage: `!xprole add @role`")
            if role.id in roles:
                return await ctx.send(f"{WC} {role.mention} already gathers essence.", delete_after=5)
            roles.append(role.id)
            self._save_xp_roles(ctx.guild.id, roles)
            await ctx.send(f"{YS} {role.mention} may now gather essence. {WS}", delete_after=8)
        elif action == "remove":
            if role is None:
                return await ctx.send("✦ Usage: `!xprole remove @role`")
            if role.id not in roles:
                return await ctx.send(f"{WC} {role.mention} is not in the list.", delete_after=5)
            roles.remove(role.id)
            self._save_xp_roles(ctx.guild.id, roles)
            await ctx.send(f"{CD} {role.mention} may no longer gather essence.", delete_after=8)
        elif action == "clear":
            self._save_xp_roles(ctx.guild.id, [])
            await ctx.send(f"{WC} All restrictions cleared. All souls may gather essence.", delete_after=8)
        else:
            return await ctx.send("✦ Usage: `!xprole add/remove/clear @role`", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="xproles")
    @owner_only()
    async def xp_roles_list(self, ctx):
        roles = self._load_xp_roles(ctx.guild.id)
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
    await bot.add_cog(Essence(bot))
