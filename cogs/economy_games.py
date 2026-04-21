import discord
from discord.ext import commands
import random

from .economy_utils import (
    MODULE, SLOT_REELS, SLOT_PAYOUTS, PAIR_MULTIPLIER, CARD_DECK,
    FD, RB, WB, WC, HS, CD, YS, WS, DM, FR,
    hand_value, card_str, resolve_bet, parse_amount, EconomyData
)

DUEL_MAX_HP   = 100
DUEL_ROUNDS   = 8

ACTION_ATTACK  = "attack"
ACTION_DEFEND  = "defend"
ACTION_SKILL   = "skill"


def calc_damage(action, target_defending):
    if action == ACTION_ATTACK:
        dmg = random.randint(15, 30)
    elif action == ACTION_SKILL:
        dmg = random.randint(30, 50) if random.random() < 0.6 else 0
    else:
        dmg = 0

    reflected = 0

    if target_defending and dmg > 0:
        if random.random() < 0.25:
            reflected = dmg
            dmg = 0
        else:
            dmg = max(1, round(dmg * 0.25))

    return dmg, reflected

def _action_label(action):
    return {"attack": "⚔ Attack", "defend": "🛡 Defend", "skill": "✨ Skill"}.get(action, action)


class BlackjackView(discord.ui.View):
    def __init__(self, cog, ctx, bet: int, player_hand: list, dealer_hand: list, deck: list):
        super().__init__(timeout=60)
        self.cog         = cog
        self.ctx         = ctx
        self.bet         = bet
        self.player_hand = player_hand
        self.dealer_hand = dealer_hand
        self.deck        = deck

    def build_embed(self, *, reveal=False, result_text: str = "") -> discord.Embed:
        pv = hand_value(self.player_hand)
        dv = hand_value(self.dealer_hand)
        ph = "  ".join(card_str(c) for c in self.player_hand)
        dh = (
            "  ".join(card_str(c) for c in self.dealer_hand)
            if reveal else
            f"{card_str(self.dealer_hand[0])}  ?"
        )
        desc = (
            f"{WC} **Wager:** {self.bet:,} Embers\n\n"
            f"{FD} **Your hand:** `{ph}` → **{pv}**\n"
            f"{CD} **Dealer:** `{dh}`"
            + (f" → **{dv}**" if reveal else "")
            + (f"\n\n{result_text}" if result_text else "")
        )
        embed = discord.Embed(
            title=f"{WS} Ember Blackjack {WS}",
            description=desc,
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Hit or Stand — the echo decides the rest.")
        return embed

    async def _end_game(self, interaction: discord.Interaction, stood: bool):
        for item in self.children:
            item.disabled = True

        pv = hand_value(self.player_hand)

        if stood:
            while hand_value(self.dealer_hand) < 17:
                self.dealer_hand.append(self.deck.pop())
        dv = hand_value(self.dealer_hand)

        user = self.cog._get_user(self.ctx.guild.id, self.ctx.author.id)

        if pv > 21:
            result = f"{CD} **Bust.** You lost **{self.bet:,} Embers**."
            user["balance"] = max(0, user.get("balance", 0) - self.bet)
        elif dv > 21 or pv > dv:
            user["balance"] = user.get("balance", 0) + self.bet
            result = f"{FD} **You win!** +**{self.bet:,} Embers**."
        elif pv == dv:
            result = f"{WC} **Draw.** Your wager is returned."
        else:
            user["balance"] = max(0, user.get("balance", 0) - self.bet)
            result = f"{CD} **Dealer wins.** You lost **{self.bet:,} Embers**."

        self.cog._save_user(self.ctx.guild.id, self.ctx.author.id, user)
        await interaction.response.edit_message(
            embed=self.build_embed(reveal=True, result_text=result), view=self
        )
        self.stop()

    @discord.ui.button(label="Hit", style=discord.ButtonStyle.primary)
    async def hit(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.ctx.author.id:
            return await interaction.response.send_message(f"{WC} This isn't your game.", ephemeral=True)
        self.player_hand.append(self.deck.pop())
        if hand_value(self.player_hand) > 21:
            await self._end_game(interaction, stood=False)
        else:
            await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="Stand", style=discord.ButtonStyle.secondary)
    async def stand(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.ctx.author.id:
            return await interaction.response.send_message(f"{WC} This isn't your game.", ephemeral=True)
        await self._end_game(interaction, stood=True)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


class DuelAcceptView(discord.ui.View):
    def __init__(self, cog, ctx, challenger: discord.Member, opponent: discord.Member, bet: int):
        super().__init__(timeout=30)
        self.cog        = cog
        self.ctx        = ctx
        self.challenger = challenger
        self.opponent   = opponent
        self.bet        = bet

    @discord.ui.button(label="Accept the Duel", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            return await interaction.response.send_message(
                f"{WC} Only {self.opponent.mention} may answer this challenge.", ephemeral=True
            )
        for item in self.children:
            item.disabled = True

        opp_data = self.cog._get_user(self.ctx.guild.id, self.opponent.id)
        if opp_data.get("balance", 0) < self.bet:
            await interaction.response.edit_message(
                content=f"{CD} {self.opponent.mention} lacks the embers to answer this challenge.",
                embed=None, view=self
            )
            return self.stop()

        battle_view = DuelBattleView(
            self.cog, self.ctx, self.challenger, self.opponent, self.bet
        )
        embed = battle_view.build_embed()
        await interaction.response.edit_message(embed=embed, view=battle_view)
        self.stop()

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            return await interaction.response.send_message(
                f"{WC} Only {self.opponent.mention} may answer this challenge.", ephemeral=True
            )
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(
            content=f"{CD} {self.opponent.mention} turned away from the challenge. The duel fades.",
            embed=None, view=self
        )
        self.stop()

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


class DuelBattleView(discord.ui.View):
    def __init__(self, cog, ctx, challenger: discord.Member, opponent: discord.Member, bet: int,
                 ch_hp: int = DUEL_MAX_HP, op_hp: int = DUEL_MAX_HP, round_num: int = 1,
                 ch_defending: bool = False, op_defending: bool = False, log: list = None):
        super().__init__(timeout=60)
        self.cog          = cog
        self.ctx          = ctx
        self.challenger   = challenger
        self.opponent     = opponent
        self.bet          = bet
        self.ch_hp        = ch_hp
        self.op_hp        = op_hp
        self.round_num    = round_num
        self.ch_defending = ch_defending
        self.op_defending = op_defending
        self.log          = log or []
        self.choices: dict[int, str] = {}

    def _hp_bar(self, hp: int, length: int = 10) -> str:
        filled = round((hp / DUEL_MAX_HP) * length)
        return "█" * filled + "░" * (length - filled)

    def build_embed(self, result_line: str = "") -> discord.Embed:
        ch_bar = self._hp_bar(self.ch_hp)
        op_bar = self._hp_bar(self.op_hp)
        waiting = {uid for uid in (self.challenger.id, self.opponent.id) if uid not in self.choices}
        pending = ""
        if waiting and not result_line:
            names = [
                self.challenger.display_name if uid == self.challenger.id else self.opponent.display_name
                for uid in waiting
            ]
            pending = f"\n\n{WC} *Waiting for: {', '.join(names)}*"

        desc = (
            f"{FD} **Round {self.round_num}** — Wager: **{self.bet:,} Embers**\n\n"
            f"**{self.challenger.display_name}**\n`{ch_bar}` {self.ch_hp} HP\n\n"
            f"**{self.opponent.display_name}**\n`{op_bar}` {self.op_hp} HP"
            + (f"\n\n{result_line}" if result_line else "")
            + pending
        )
        if self.log:
            desc += f"\n\n{CD} *{self.log[-1]}*"

        embed = discord.Embed(
            title=f"{HS} Ember Duel {HS}",
            description=desc,
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="⚔ Attack · 🛡 Defend · ✨ Skill  —  Choose wisely. The echo watches.")
        return embed

    async def _handle_action(self, interaction: discord.Interaction, action: str):
        uid = interaction.user.id
        if uid not in (self.challenger.id, self.opponent.id):
            return await interaction.response.send_message(f"{WC} You are not part of this duel.", ephemeral=True)
        if uid in self.choices:
            return await interaction.response.send_message(f"{WC} You already chose **{_action_label(self.choices[uid])}** this round.", ephemeral=True)

        self.choices[uid] = action
        await interaction.response.send_message(f"{YS} You chose **{_action_label(action)}**. Waiting for opponent...", ephemeral=True)

        if self.challenger.id in self.choices and self.opponent.id in self.choices:
            await self._resolve_round(interaction)

    async def _resolve_round(self, interaction: discord.Interaction):
        try:
            ch_action = self.choices[self.challenger.id]
            op_action = self.choices[self.opponent.id]

            ch_dmg, ch_reflect = calc_damage(ch_action, op_action == ACTION_DEFEND)
            op_dmg, op_reflect = calc_damage(op_action, ch_action == ACTION_DEFEND)

            new_op_hp = max(0, self.op_hp - ch_dmg)
            new_ch_hp = max(0, self.ch_hp - op_dmg)

            new_ch_hp = max(0, new_ch_hp - ch_reflect)
            new_op_hp = max(0, new_op_hp - op_reflect)

            log_line = (
                        f"{self.challenger.display_name} used **{_action_label(ch_action)}** → {ch_dmg} dmg"
                        + (f" (+{ch_reflect} reflected)" if ch_reflect else "")
                        + " | "
                        + f"{self.opponent.display_name} used **{_action_label(op_action)}** → {op_dmg} dmg"
                        + (f" (+{op_reflect} reflected)" if op_reflect else "")
                    )
            new_log = self.log + [log_line]

            if new_ch_hp == 0 or new_op_hp == 0 or self.round_num >= DUEL_ROUNDS:
                await self._end_duel(interaction, new_ch_hp, new_op_hp, log_line, ch_action, op_action)
                return

            next_view = DuelBattleView(
                self.cog, self.ctx, self.challenger, self.opponent, self.bet,
                ch_hp=new_ch_hp, op_hp=new_op_hp,
                round_num=self.round_num + 1,
                ch_defending=(ch_action == ACTION_DEFEND),
                op_defending=(op_action == ACTION_DEFEND),
                log=new_log,
            )
            await interaction.message.edit(embed=next_view.build_embed(), view=next_view)
            self.stop()
        except Exception as e:
            import traceback
            await interaction.channel.send(f"```\n{traceback.format_exc()}\n```")

    async def _end_duel(self, interaction: discord.Interaction, ch_hp: int, op_hp: int,
                        log_line: str, ch_action: str, op_action: str):
        for item in self.children:
            item.disabled = True

        ch_data = self.cog._get_user(self.ctx.guild.id, self.challenger.id)
        op_data = self.cog._get_user(self.ctx.guild.id, self.opponent.id)

        if ch_hp > op_hp:
            winner, loser     = self.challenger, self.opponent
            winner_d, loser_d = ch_data, op_data
        elif op_hp > ch_hp:
            winner, loser     = self.opponent, self.challenger
            winner_d, loser_d = op_data, ch_data
        else:
            result_line = f"{WC} **The echo stirs.** Both warriors fall at once — the wager is returned."
            embed = discord.Embed(
                title=f"{HS} Ember Duel — Draw {HS}",
                description=(
                    f"{FD} **Round {self.round_num}** — Wager: **{self.bet:,} Embers**\n\n"
                    f"**{self.challenger.display_name}** — {ch_hp} HP\n"
                    f"**{self.opponent.display_name}** — {op_hp} HP\n\n"
                    f"{result_line}\n\n{CD} *{log_line}*"
                ),
                color=discord.Color.from_rgb(208, 208, 208),
            )
            embed.set_footer(text="The echo remembers the fallen.")
            await interaction.message.edit(embed=embed, view=self)
            self.stop()
            return

        winner_d["balance"] = winner_d.get("balance", 0) + self.bet
        loser_d["balance"]  = max(0, loser_d.get("balance", 0) - self.bet)
        self.cog._save_user(self.ctx.guild.id, winner.id, winner_d)
        self.cog._save_user(self.ctx.guild.id, loser.id, loser_d)

        embed = discord.Embed(
            title=f"{HS} Ember Duel — Victory {HS}",
            description=(
                f"{FD} **Round {self.round_num}** — Wager: **{self.bet:,} Embers**\n\n"
                f"**{self.challenger.display_name}** — {ch_hp} HP\n"
                f"**{self.opponent.display_name}** — {op_hp} HP\n\n"
                f"{YS} **{winner.display_name}** wins **{self.bet:,} Embers**!\n\n"
                f"{CD} *{log_line}*"
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="The echo crowns the worthy.")
        await interaction.message.edit(embed=embed, view=self)
        self.stop()

    @discord.ui.button(label="⚔ Attack", style=discord.ButtonStyle.danger)
    async def attack(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._handle_action(interaction, ACTION_ATTACK)

    @discord.ui.button(label="🛡 Defend", style=discord.ButtonStyle.secondary)
    async def defend(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._handle_action(interaction, ACTION_DEFEND)

    @discord.ui.button(label="✨ Skill", style=discord.ButtonStyle.primary)
    async def skill(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._handle_action(interaction, ACTION_SKILL)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


class EmbersGames(commands.Cog, EconomyData):
    def __init__(self, bot):
        commands.Cog.__init__(self)
        EconomyData.__init__(self, bot)
        self.bot = bot

    @commands.command(name="coinflip", aliases=["cf", "flip"])
    async def coinflip(self, ctx, bet: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        user = self._get_user(ctx.guild.id, ctx.author.id)
        bet, err = resolve_bet(user, bet)
        if err:
            return await ctx.send(err)
        if bet <= 0:
            return await ctx.send("✦ Your wager must be greater than 0.")
        if user.get("balance", 0) < bet:
            return await ctx.send(f"✦ Not enough Embers. You hold **{user.get('balance',0):,}**.")

        won  = random.random() < 0.5
        side = random.choice(["Heads", "Tails"])
        if won:
            user["balance"] = user.get("balance", 0) + bet
            result = f"{FD} **{side}** — You win **+{bet:,} Embers**!"
        else:
            user["balance"] = max(0, user.get("balance", 0) - bet)
            result = f"{CD} **{side}** — You lose **{bet:,} Embers**."
        self._save_user(ctx.guild.id, ctx.author.id, user)

        embed = discord.Embed(
            title=f"{WS} Ember Flip {WS}",
            description=(
                f"{WC} **Wager:** {bet:,} Embers\n\n"
                f"{result}\n\n"
                f"Balance: **{user['balance']:,}**"
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="The echo does not choose sides.")
        await ctx.send(embed=embed)

    @commands.command(name="blackjack", aliases=["bj"])
    async def blackjack(self, ctx, bet: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        user = self._get_user(ctx.guild.id, ctx.author.id)
        bet, err = resolve_bet(user, bet)
        if err:
            return await ctx.send(err)
        if bet <= 0:
            return await ctx.send("✦ Your wager must be greater than 0.")
        if user.get("balance", 0) < bet:
            return await ctx.send(f"✦ Not enough Embers. You hold **{user.get('balance',0):,}**.")

        deck        = random.sample(CARD_DECK, len(CARD_DECK))
        player_hand = [deck.pop(), deck.pop()]
        dealer_hand = [deck.pop(), deck.pop()]
        view        = BlackjackView(self, ctx, bet, player_hand, dealer_hand, deck)

        player_bj = hand_value(player_hand) == 21
        dealer_bj = hand_value(dealer_hand) == 21

        if player_bj:
            for item in view.children:
                item.disabled = True
            if dealer_bj:
                result = f"{WC} **Push.** Both drew Blackjack — wager returned."
            else:
                winnings        = int(bet * 1.5)
                user["balance"] = user.get("balance", 0) + winnings
                self._save_user(ctx.guild.id, ctx.author.id, user)
                result = f"{FD} **Blackjack!** +**{winnings:,} Embers** (1.5×)."
            return await ctx.send(embed=view.build_embed(reveal=True, result_text=result), view=view)

        await ctx.send(embed=view.build_embed(), view=view)

    @commands.command(name="slots")
    async def slots(self, ctx, bet: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        user = self._get_user(ctx.guild.id, ctx.author.id)
        bet, err = resolve_bet(user, bet)
        if err:
            return await ctx.send(err)
        if bet <= 0:
            return await ctx.send("✦ Your wager must be greater than 0.")
        if user.get("balance", 0) < bet:
            return await ctx.send(f"✦ Not enough Embers. You hold **{user.get('balance',0):,}**.")

        reels      = tuple(random.choice(SLOT_REELS) for _ in range(3))
        multiplier = SLOT_PAYOUTS.get(reels, 0)

        if multiplier == 0 and len(set(reels)) == 2:
            multiplier = PAIR_MULTIPLIER

        if multiplier > 0:
            winnings        = int(bet * multiplier)
            user["balance"] = user.get("balance", 0) + winnings
            if multiplier >= 1:
                result = f"{FD} **You win! +{winnings:,} Embers** ({multiplier}×)"
            else:
                result = f"{YS} **Pair!** +{winnings:,} Embers (0.5×)"
        else:
            user["balance"] = max(0, user.get("balance", 0) - bet)
            result = f"{CD} **No match.** You lost **{bet:,} Embers**."

        self._save_user(ctx.guild.id, ctx.author.id, user)

        embed = discord.Embed(
            title=f"{WS} Ember Slots {WS}",
            description=(
                f"{WC} **Wager:** {bet:,} Embers\n\n"
                f"┃ {reels[0]}  {reels[1]}  {reels[2]} ┃\n\n"
                f"{result}\n\n"
                f"Balance: **{user['balance']:,}**"
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Three of a kind. The echo does not forget.")
        await ctx.send(embed=embed)

    @commands.command(name="duel")
    async def duel(self, ctx, member: discord.Member, bet: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        if member.bot or member == ctx.author:
            return await ctx.send("✦ You cannot challenge this soul.")
        bet_amt, err = parse_amount(bet)
        if err:
            return await ctx.send(err)
        if bet_amt <= 0:
            return await ctx.send("✦ Your wager must be greater than 0.")

        challenger_data = self._get_user(ctx.guild.id, ctx.author.id)
        if challenger_data.get("balance", 0) < bet_amt:
            return await ctx.send(f"✦ Not enough Embers. You hold **{challenger_data.get('balance',0):,}**.")

        opponent_data = self._get_user(ctx.guild.id, member.id)
        if opponent_data.get("balance", 0) < bet_amt:
            return await ctx.send(f"✦ {member.mention} does not hold enough Embers to answer this wager.")

        embed = discord.Embed(
            title=f"{HS} Duel Challenge {HS}",
            description=(
                f"{WC} **{ctx.author.display_name}** challenges {member.mention} to combat.\n\n"
                f"{FD} **Wager:** {bet_amt:,} Embers each\n\n"
                f"Each fighter has **{DUEL_MAX_HP} HP**. Choose between:\n"
                f"⚔ **Attack** — 15–30 damage\n"
                f"🛡 **Defend** —  75% dmg reduction, 25% reflect \n"
                f"✨ **Skill** — 60% chance of 30–50 damage, 40% miss\n\n"
                f"{CD} {member.mention}, accept or decline within **30 seconds**."
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Both players choose simultaneously. The echo watches.")
        view = DuelAcceptView(self, ctx, ctx.author, member, bet_amt)
        await ctx.send(embed=embed, view=view)

    @commands.command(name="roulette", aliases=["rl"])
    async def roulette(self, ctx, bet: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        user = self._get_user(ctx.guild.id, ctx.author.id)
        bet, err = resolve_bet(user, bet)
        if err:
            return await ctx.send(err)
        if bet <= 0:
            return await ctx.send("✦ Your wager must be greater than 0.")
        if user.get("balance", 0) < bet:
            return await ctx.send(f"✦ Not enough Embers. You hold **{user.get('balance',0):,}**.")

        chamber = random.randint(1, 6)
        fired   = chamber == 1

        if fired:
            user["balance"] = max(0, user.get("balance", 0) - bet)
            result = (
                f"{CD} **The chamber was loaded.**\n"
                f"You lost **{bet:,} Embers**. The echo grows quiet."
            )
        else:
            winnings        = max(1, int(bet * 0.2))
            user["balance"] = user.get("balance", 0) + winnings
            result = (
                f"{FD} **Click.** The chamber was empty.\n"
                f"You survived and gained **+{winnings:,} Embers**."
            )

        self._save_user(ctx.guild.id, ctx.author.id, user)

        embed = discord.Embed(
            title=f"{RB} Russian Roulette {RB}",
            description=(
                f"{WC} **Wager:** {bet:,} Embers\n"
                f"Chamber **{chamber}** of 6\n\n"
                f"{result}\n\n"
                f"Balance: **{user['balance']:,}**"
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="The echo does not flinch. Will you?")
        await ctx.send(embed=embed)

    @commands.command(name="guess")
    async def guess(self, ctx, bet: str, number: int):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        user = self._get_user(ctx.guild.id, ctx.author.id)
        bet, err = resolve_bet(user, bet)
        if err:
            return await ctx.send(err)
        if bet <= 0:
            return await ctx.send("✦ Your wager must be greater than 0.")
        if not 1 <= number <= 10:
            return await ctx.send("✦ Your guess must be between **1** and **10**.")
        if user.get("balance", 0) < bet:
            return await ctx.send(f"✦ Not enough Embers. You hold **{user.get('balance',0):,}**.")

        answer = random.randint(1, 10)
        diff   = abs(number - answer)

        if diff == 0:
            winnings        = bet * 8
            user["balance"] = user.get("balance", 0) + winnings
            result = f"{FD} **Exact.** The echo whispered **{answer}**. You win **+{winnings:,} Embers** (8×)!"
        elif diff == 1:
            winnings        = bet * 2
            user["balance"] = user.get("balance", 0) + winnings
            result = f"{YS} **So close.** The echo whispered **{answer}**. You win **+{winnings:,} Embers** (2×)."
        else:
            user["balance"] = max(0, user.get("balance", 0) - bet)
            result = f"{CD} **Wrong.** The echo whispered **{answer}**. You lost **{bet:,} Embers**."

        self._save_user(ctx.guild.id, ctx.author.id, user)

        embed = discord.Embed(
            title=f"{WC} Number Guess {WC}",
            description=(
                f"{WC} **Wager:** {bet:,} Embers\n"
                f"Your guess: **{number}**\n\n"
                f"{result}\n\n"
                f"Balance: **{user['balance']:,}**"
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="The echo chose. Did you listen?")
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(EmbersGames(bot))
