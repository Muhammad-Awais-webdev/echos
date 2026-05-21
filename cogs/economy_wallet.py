import discord
from discord.ext import commands
import random
import time
from typing import Optional

import db as database
from enums import Cooldown
from .economy_utils import (
    MODULE, DAILY_MIN, DAILY_MAX, WORK_MIN, WORK_MAX, WORK_COOLDOWN,
    ROB_COOLDOWN, ROB_SUCCESS_CHANCE, ROB_STEAL_MIN, ROB_STEAL_MAX, ROB_FAIL_PENALTY,
    FD, RB, WB, WC, HS, CD, YS, WS,
    phase_label, xp_for_level, level_from_xp,
    WORK_LINES, owner_only, parse_amount,
)

PROTECTED_USERS = {713421146896203859, 952049826089037894}


class EssenceWallet(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ── Leaderboard ───────────────────────────────────────────────────────────

    @commands.command(name="richest")
    async def richest(self, ctx):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        all_u   = await database.get_all_users(self.bot.db, ctx.guild.id)
        sorted_ = sorted(all_u, key=lambda u: u["balance"], reverse=True)[:10]
        medals  = ["🥇", "🥈", "🥉"]
        lines   = []
        for i, udata in enumerate(sorted_):
            m    = ctx.guild.get_member(udata["user_id"])
            name = m.display_name if m else "Unknown Soul"
            pre  = medals[i] if i < 3 else f"`{i+1}.`"
            lines.append(f"{pre} **{name}** — {FD} {udata['balance']:,}")
        embed = discord.Embed(
            title=f"{FD} Ember Holders {FD}",
            description="\n".join(lines) or "No embers have been gathered.",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Echo remembers those who hold.")
        await ctx.send(embed=embed)

    # ── Daily / Work ──────────────────────────────────────────────────────────

    @commands.command(name="gather")
    async def gather(self, ctx):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        user      = await database.get_user(self.bot.db, ctx.guild.id, ctx.author.id)
        now       = time.time()
        last_used = await database.get_cooldown(self.bot.db, ctx.guild.id, ctx.author.id, Cooldown.DAILY)
        if now - last_used < 86400:
            rem  = 86400 - (now - last_used)
            h, m = int(rem // 3600), int((rem % 3600) // 60)
            return await ctx.send(f"{WC} The echo is still gathering. Return in **{h}h {m}m**.")
        amount          = random.randint(DAILY_MIN, DAILY_MAX)
        user["balance"] = user.get("balance", 0) + amount
        await database.save_user(self.bot.db, user)
        await database.set_cooldown(self.bot.db, ctx.guild.id, ctx.author.id, Cooldown.DAILY, now)
        embed = discord.Embed(
            title=f"{FD} Embers Answered {FD}",
            description=(
                f"{YS} **{amount} Embers** gathered {YS}\n\n"
                f"Wallet: **{user['balance']:,}**\n\n"
                "Return tomorrow for more."
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="The echo rewards presence.")
        await ctx.send(embed=embed)

    @commands.command(name="invoke")
    async def invoke_work(self, ctx):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        user      = await database.get_user(self.bot.db, ctx.guild.id, ctx.author.id)
        now       = time.time()
        last_used = await database.get_cooldown(self.bot.db, ctx.guild.id, ctx.author.id, Cooldown.WORK)
        if now - last_used < WORK_COOLDOWN:
            rem = WORK_COOLDOWN - (now - last_used)
            m   = int(rem // 60)
            return await ctx.send(f"{WC} The echo is weary. Invoke again in **{m}m**.")
        amount          = random.randint(WORK_MIN, WORK_MAX)
        user["balance"] = user.get("balance", 0) + amount
        await database.save_user(self.bot.db, user)
        await database.set_cooldown(self.bot.db, ctx.guild.id, ctx.author.id, Cooldown.WORK, now)
        line, footer = random.choice(WORK_LINES)
        embed = discord.Embed(
            title=f"{WS} The Echo Answered {WS}",
            description=line.format(n=amount) + f"\n\nWallet: **{user['balance']:,}**",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text=footer)
        await ctx.send(embed=embed)

    # ── Balance / Pay ─────────────────────────────────────────────────────────

    @commands.command(name="bal")
    async def embers(self, ctx, member: Optional[discord.Member] = None):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        target = member or ctx.author
        user   = await database.get_user(self.bot.db, ctx.guild.id, target.id)
        await ctx.send(
            f"{FD} **{target.display_name}** — Wallet: **{user['balance']:,}** | "
            f"Bank: **{user['bank_balance']:,}** Embers"
        )

    @commands.command(name="pay")
    async def pay(self, ctx, member: discord.Member, amount: str):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        if member.bot or member == ctx.author:
            return await ctx.send("✦ Invalid offering.")
        amt, err = parse_amount(amount)
        if err:
            return await ctx.send(err)
        if amt <= 0:
            return await ctx.send("✦ Invalid offering.")
        sender = await database.get_user(self.bot.db, ctx.guild.id, ctx.author.id)
        if sender.get("balance", 0) < amt:
            return await ctx.send(f"✦ Not enough Embers. You hold **{sender['balance']:,}**.")
        receiver = await database.get_user(self.bot.db, ctx.guild.id, member.id)
        sender["balance"]   -= amt
        receiver["balance"]  = receiver.get("balance", 0) + amt
        await database.save_user(self.bot.db, sender)
        await database.save_user(self.bot.db, receiver)
        await ctx.send(f"{FD} **{ctx.author.display_name}** offered **{amt:,} Embers** to **{member.display_name}**. {RB}")

    # ── Bank ──────────────────────────────────────────────────────────────────

    @commands.command(name="deposit", aliases=["dep"])
    async def deposit(self, ctx, amount: str):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        user   = await database.get_user(self.bot.db, ctx.guild.id, ctx.author.id)
        wallet = user.get("balance", 0)
        bank   = user.get("bank_balance", 0)
        total_wealth = wallet + bank
        bank_limit = int(total_wealth * 0.75)
        max_deposit = max(0, bank_limit - bank)

        if amount.lower() == "all":
            amt = min(wallet, max_deposit)
        else:
            amt, err = parse_amount(amount)
            if err:
                return await ctx.send(err)

        if amt <= 0:
            if bank >= bank_limit:
                return await ctx.send(
                    f"✦ Your vault has reached its limit. Bank balance (**{bank:,}**) "
                    f"is already at or above 75% of your total wealth (**{total_wealth:,}**)."
                )
            return await ctx.send("✦ Must deposit more than 0.")

        if wallet < amt:
            return await ctx.send(f"✦ Not enough in your wallet. You hold **{wallet:,}**.")

        if bank + amt > bank_limit:
            return await ctx.send(
                f"✦ Your vault cannot exceed 75% of your total wealth (**{bank_limit:,}** Embers). "
                f"You can deposit at most **{max_deposit:,}** Embers."
            )

        user["balance"]      = wallet - amt
        user["bank_balance"] = bank + amt
        await database.save_user(self.bot.db, user)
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
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        user = await database.get_user(self.bot.db, ctx.guild.id, ctx.author.id)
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
        await database.save_user(self.bot.db, user)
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
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        target = member or ctx.author
        user   = await database.get_user(self.bot.db, ctx.guild.id, target.id)
        total_wealth = user['balance'] + user['bank_balance']
        bank_limit = int(total_wealth * 0.75)
        embed  = discord.Embed(
            title=f"{WC} Ember Vault — {target.display_name} {WC}",
            description=(
                f"{FD} **Wallet:** {user['balance']:,} Embers\n"
                f"{WS} **Vault:** {user['bank_balance']:,} / {bank_limit:,} Embers (Max 75%)\n\n"
                f"**Total Wealth:** {total_wealth:,} Embers"
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Banked embers cannot be stolen. The vault holds.")
        await ctx.send(embed=embed)

    # ── Bounties ──────────────────────────────────────────────────────────────

    @commands.group(name="bounty", invoke_without_command=True)
    async def bounty(self, ctx, member: Optional[discord.Member] = None):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        target = member or ctx.author
        bounties = await database.get_bounties(self.bot.db, ctx.guild.id, target.id)
        
        if not bounties:
            embed = discord.Embed(
                title=f"{WC} No Price on Their Head {WC}",
                description=f"The echo whispers nothing of **{target.display_name}**.",
                color=discord.Color.from_rgb(208, 208, 208),
            )
            return await ctx.send(embed=embed)
            
        total = sum(b["amount"] for b in bounties)
        lines = []
        for b in bounties:
            placer = ctx.guild.get_member(b["placer_id"])
            placer_name = placer.display_name if placer else "Unknown Soul"
            lines.append(f"• **{b['amount']:,} Embers** from {placer_name}")
            
        embed = discord.Embed(
            title=f"{RB} Bounty: {target.display_name} {RB}",
            description=(
                f"The echo demands a price of **{total:,} Embers** for their fall.\n\n"
                + "\n".join(lines)
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Claim this by successfully robbing them.")
        await ctx.send(embed=embed)

    @bounty.command(name="place", aliases=["add"])
    async def bounty_place(self, ctx, member: discord.Member, amount: str):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        if member.bot or member == ctx.author:
            return await ctx.send("✦ The echo rejects this bounty.")
            
        amt, err = parse_amount(amount)
        if err:
            return await ctx.send(err)
        if amt <= 0:
            return await ctx.send("✦ The bounty must be greater than 0.")
            
        placer = await database.get_user(self.bot.db, ctx.guild.id, ctx.author.id)
        if placer.get("balance", 0) < amt:
            return await ctx.send(f"✦ Not enough Embers. You hold **{placer.get('balance',0):,}**.")
            
        placer["balance"] -= amt
        await database.save_user(self.bot.db, placer)
        await database.add_bounty(self.bot.db, ctx.guild.id, member.id, ctx.author.id, amt)
        
        await ctx.send(f"{FD} **{ctx.author.display_name}** has placed a bounty of **{amt:,} Embers** on **{member.display_name}**. The hunt begins. {RB}")

    # ── Rob ───────────────────────────────────────────────────────────────────

    @commands.command(name="rob")
    async def rob(self, ctx, member: discord.Member):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        if member.bot or member == ctx.author:
            return await ctx.send("✦ You cannot rob this soul.")

        robber   = await database.get_user(self.bot.db, ctx.guild.id, ctx.author.id)
        victim   = await database.get_user(self.bot.db, ctx.guild.id, member.id)
        now      = time.time()
        rob_last = await database.get_cooldown(self.bot.db, ctx.guild.id, ctx.author.id, Cooldown.ROB)

        if now - rob_last < ROB_COOLDOWN:
            rem = ROB_COOLDOWN - (now - rob_last)
            m   = int(rem // 60)
            return await ctx.send(f"{WC} The echo watches. Lay low for **{m}m** before striking again.")

        victim_wallet = victim.get("balance", 0)
        if victim_wallet < 50:
            return await ctx.send(f"{CD} **{member.display_name}** keeps nothing in their wallet. The echo spares the cautious.")

        # Burn the cooldown on any real attempt
        await database.set_cooldown(self.bot.db, ctx.guild.id, ctx.author.id, Cooldown.ROB, now)

        if member.id in PROTECTED_USERS:
            penalty = min(max(1, int(robber["balance"] * ROB_FAIL_PENALTY)), robber["balance"])
            robber["balance"] = max(0, robber["balance"] - penalty)
            victim["balance"] = victim.get("balance", 0) + penalty
            await database.save_user(self.bot.db, robber)
            await database.save_user(self.bot.db, victim)
            embed = discord.Embed(
                title=f"{CD} The Shadows Betrayed You {CD}",
                description=(
                    f"{WC} You were caught in the act. **{member.display_name}** turned the echo against you.\n"
                    f"You lost **{penalty:,} Embers** as punishment, which were granted to **{member.display_name}**! {CD}\n\n"
                    f"Your wallet: **{robber['balance']:,}**"
                ),
                color=discord.Color.from_rgb(208, 208, 208),
            )
            embed.set_footer(text="The echo remembers the foolish.")
            return await ctx.send(embed=embed)  # cooldown already set above

        if random.random() < ROB_SUCCESS_CHANCE:
            pct    = random.uniform(ROB_STEAL_MIN, ROB_STEAL_MAX)
            stolen = max(1, int(victim_wallet * pct))
            robber["balance"] = robber.get("balance", 0) + stolen
            victim["balance"] = max(0, victim_wallet - stolen)
            
            bounties = await database.get_bounties(self.bot.db, ctx.guild.id, member.id)
            bounty_total = sum(b["amount"] for b in bounties)
            if bounty_total > 0:
                robber["balance"] = robber.get("balance", 0) + bounty_total
                await database.clear_bounties(self.bot.db, ctx.guild.id, member.id)
                bounty_msg = f"\n{YS} You claimed the bounty of **{bounty_total:,} Embers** on their head!"
            else:
                bounty_msg = ""
                
            await database.save_user(self.bot.db, robber)
            await database.save_user(self.bot.db, victim)
            embed = discord.Embed(
                title=f"{FD} The Shadows Delivered {FD}",
                description=(
                    f"{WC} You slipped into the dark and seized **{stolen:,} Embers**\n"
                    f"from **{member.display_name}**'s wallet. {RB}"
                    f"{bounty_msg}\n\n"
                    f"Your wallet: **{robber['balance']:,}**"
                ),
                color=discord.Color.from_rgb(208, 208, 208),
            )
            embed.set_footer(text="The echo does not judge. It only watches.")
        else:
            penalty = min(max(1, int(robber["balance"] * ROB_FAIL_PENALTY)), robber["balance"])
            robber["balance"] = max(0, robber["balance"] - penalty)
            victim["balance"] = victim.get("balance", 0) + penalty
            await database.save_user(self.bot.db, robber)
            await database.save_user(self.bot.db, victim)
            embed = discord.Embed(
                title=f"{CD} The Shadows Betrayed You {CD}",
                description=(
                    f"{WC} You were caught in the act. **{member.display_name}** turned the echo against you.\n"
                    f"You lost **{penalty:,} Embers** as punishment, which were granted to **{member.display_name}**! {CD}\n\n"
                    f"Your wallet: **{robber['balance']:,}**"
                ),
                color=discord.Color.from_rgb(208, 208, 208),
            )
            embed.set_footer(text="The echo does not forget your failures.")
        await ctx.send(embed=embed)

    # ── Owner commands ────────────────────────────────────────────────────────

    @commands.command(name="resetrobcd", aliases=["rr", "rrcd"])
    @owner_only()
    async def reset_rob_cd(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        await database.set_cooldown(self.bot.db, ctx.guild.id, member.id, Cooldown.ROB, 0.0)
        await ctx.send(f"{FD} Cooldown reset for **{member.display_name}**.")

    @commands.command(name="giveembers", aliases=["gae", "ge"])
    @owner_only()
    async def give_embers(self, ctx, member: discord.Member, amount: str):
        amt, err = parse_amount(amount)
        if err:
            return await ctx.send(err)
        user = await database.get_user(self.bot.db, ctx.guild.id, member.id)
        user["balance"] = user.get("balance", 0) + amt
        await database.save_user(self.bot.db, user)
        await ctx.send(f"{FD} Granted **{amt:,} Embers** to **{member.display_name}**.")

    @commands.command(name="setphase")
    @owner_only()
    async def set_phase(self, ctx, member: discord.Member, level: int):
        if level < 0:
            return await ctx.send("✦ Phase must be 0 or higher.")
        user       = await database.get_user(self.bot.db, ctx.guild.id, member.id)
        user["xp"] = xp_for_level(level)
        await database.save_user(self.bot.db, user)
        await ctx.send(f"{WC} Set **{member.display_name}** to **{phase_label(level)}**.")


async def setup(bot):
    await bot.add_cog(EssenceWallet(bot))
