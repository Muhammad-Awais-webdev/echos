"""Discord party games. Word Rush uses the public-domain dwyl/english-words list."""
import asyncio
import random
from collections import Counter
from copy import copy
from pathlib import Path

import aiosqlite
import discord
from discord.ext import commands

import db
from .economy_utils import MODULE

PROMPTS = (
    "Tell someone one specific thing you appreciated this week.",
    "Send a friend a song that reminded you of them.",
    "Thank someone who usually works behind the scenes.",
    "Leave an encouraging comment on something someone made.",
    "Offer to take one small chore off someone's plate.",
    "Check in with someone you haven't heard from lately.",
)
LINES = ((0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6))
SIGILS = ("Moon", "Star", "Sun", "Leaf")


async def allowed(ctx, member):
    participant = copy(ctx)
    participant.author = member
    return not member.bot and await ctx.bot.can_run(participant)


class Panel(discord.ui.View):
    def __init__(self, ctx, timeout=90):
        super().__init__(timeout=timeout)
        self.ctx = ctx
        self.lock = asyncio.Lock()
        self.message = None

    async def send(self, content):
        self.message = await self.ctx.send(content, view=self)

    def button(self, label, handler, value=None, row=None, disabled=False):
        button = discord.ui.Button(label=label, row=row, disabled=disabled)

        async def click(i):
            if not await allowed(self.ctx, i.user):
                return await i.response.send_message("Access required.", ephemeral=True)
            async with self.lock:
                if self.is_finished() or button not in self.children:
                    return await i.response.send_message("This turn has ended.", ephemeral=True)
                await handler(i, value)
        button.callback = click
        self.add_item(button)

    async def finish(self, i, message):
        self.stop()
        await i.response.edit_message(content=message, view=None)

    async def on_timeout(self):
        async with self.lock:
            if self.message:
                try:
                    await self.message.edit(content="Time is up. Start a new game to play again.", view=None)
                except discord.NotFound:
                    pass


class Match(Panel):
    def __init__(self, ctx, opponent, game):
        super().__init__(ctx)
        self.players = [ctx.author, opponent]
        self.game = game
        self.invite()

    def invite(self):
        self.clear_items()
        self.button("Accept", self.answer, True)
        self.button("Decline", self.answer, False)

    async def answer(self, i, accept):
        if i.user != self.players[1]:
            return await i.response.send_message("Only the invited player can answer.", ephemeral=True)
        if not accept:
            return await self.finish(i, "Challenge declined.")
        self.board = [""] * 9
        self.turn = 0
        self.scores = Counter()
        self.choices = {}
        await self.render(i)

    async def render(self, i, result=""):
        self.clear_items()
        if self.game == "Tic-Tac-Toe":
            for pos, mark in enumerate(self.board):
                self.button(mark or str(pos + 1), self.move, pos, pos // 3, bool(mark))
            prompt = f"{self.players[self.turn].mention}, choose a square."
        else:
            for choice in ("Rock", "Paper", "Scissors"):
                self.button(choice, self.choose, choice)
            prompt = "Choose privately. First to two wins."
        await i.response.edit_message(content=f"**{self.game}** {result}\n{prompt}", view=self)

    async def end_match(self, i, result):
        self.clear_items()
        self.button("Rematch", self.rematch)
        await i.response.edit_message(content=result, view=self)

    async def rematch(self, i, _):
        if i.user not in self.players:
            return await i.response.send_message("Players only.", ephemeral=True)
        self.players = [i.user, next(p for p in self.players if p != i.user)]
        self.invite()
        await i.response.edit_message(content=f"{self.players[1].mention}, play again?", view=self)

    async def move(self, i, pos):
        if i.user != self.players[self.turn] or self.board[pos]:
            return await i.response.send_message("Wait for your turn.", ephemeral=True)
        mark = "XO"[self.turn]
        self.board[pos] = mark
        board_text = "\n".join(" ".join(x or "·" for x in self.board[n:n+3]) for n in (0,3,6))
        if any(all(self.board[p] == mark for p in line) for line in LINES):
            return await self.end_match(i, f"{i.user.mention} wins!\n{board_text}")
        if all(self.board):
            return await self.end_match(i, f"Draw!\n{board_text}")
        self.turn = 1 - self.turn
        await self.render(i)

    async def choose(self, i, choice):
        if i.user not in self.players or i.user.id in self.choices:
            return await i.response.send_message("Only one pick per player each round.", ephemeral=True)
        self.choices[i.user.id] = choice
        if len(self.choices) == 1:
            return await i.response.send_message(f"You picked {choice}.", ephemeral=True)
        a, b = self.players
        left, right = self.choices[a.id], self.choices[b.id]
        result = f"{a.mention} {left} · {b.mention} {right}"
        if left != right:
            beats = {"Rock":"Scissors", "Paper":"Rock", "Scissors":"Paper"}
            winner = a if beats[left] == right else b
            self.scores[winner.id] += 1
            if self.scores[winner.id] == 2:
                return await self.end_match(i, f"{result}\n{winner.mention} wins!")
        self.choices.clear()
        await self.render(i, f"{result} ({self.scores[a.id]}–{self.scores[b.id]})")


class Kindness(Panel):
    def __init__(self, ctx):
        super().__init__(ctx, timeout=300)
        self.prompt = random.choice(PROMPTS)
        for action in ("Another idea", "I did it", "Dismiss"):
            self.button(action, self.respond, action)

    async def respond(self, i, action):
        if i.user != self.ctx.author:
            return await i.response.send_message("Use !wholesome for your own prompt.", ephemeral=True)
        if action == "Another idea":
            self.prompt = random.choice([p for p in PROMPTS if p != self.prompt])
            return await i.response.edit_message(content=self.prompt, view=self)
        await self.finish(i, "Kindness prompt closed.")
        if action == "I did it":
            await i.followup.send("Thanks for making someone's day a little brighter.", ephemeral=True)


async def award(event, guild, crew, amount, path=None):
    paid = []
    async with aiosqlite.connect(path or db.DB_PATH) as conn:
        await conn.execute("BEGIN IMMEDIATE")
        for user in crew:
            cursor = await conn.execute("""
                INSERT OR IGNORE INTO heist_rewards SELECT ?, ?, ?, unixepoch()
                WHERE NOT EXISTS (SELECT 1 FROM heist_rewards WHERE guild_id=? AND user_id=?
                                  AND awarded_at > unixepoch()-3600)
            """, (event, guild, user, guild, user))
            if cursor.rowcount:
                await conn.execute("""
                    INSERT INTO economy_users(guild_id,user_id,balance) VALUES (?,?,?)
                    ON CONFLICT(guild_id,user_id) DO UPDATE SET balance=balance+excluded.balance
                """, (guild, user, amount))
                paid.append(user)
        await conn.commit()
    return paid


class Vault(Panel):
    def __init__(self, ctx):
        super().__init__(ctx, timeout=60)
        self.crew = [ctx.author.id]
        self.depth = 1
        for action in ("Join", "Leave", "Start", "Cancel"):
            self.button(action, self.lobby, action)

    def roster(self):
        return "**Ember Vault** · 2–5 players · one reward per player per hour\n" + " ".join(f"<@{u}>" for u in self.crew)

    async def lobby(self, i, action):
        user = i.user.id
        if action == "Join" and user not in self.crew and len(self.crew) < 5:
            self.crew.append(user)
        elif action == "Leave" and user in self.crew[1:]:
            self.crew.remove(user)
        elif action == "Cancel" and user == self.crew[0]:
            return await self.finish(i, "The host closed the lobby.")
        elif action == "Start" and user == self.crew[0] and len(self.crew) >= 2:
            return await self.puzzle(i)
        else:
            return await i.response.send_message("Only the host can start or cancel. Join once, with room in the crew.", ephemeral=True)
        await i.response.edit_message(content=self.roster(), view=self)

    async def puzzle(self, i):
        self.clear_items()
        self.step = 0
        self.sequence = random.choices(SIGILS, k=len(self.crew) + self.depth - 1)
        for symbol in SIGILS:
            self.button(symbol, self.press, symbol)
        await i.response.edit_message(content=self.clue(), view=self)

    def clue(self):
        seq = self.sequence if self.depth == 1 else self.sequence[::-1]
        order = "left to right" if self.depth == 1 else "right to left"
        player = self.crew[self.step % len(self.crew)]
        return f"Read {order}: **{' · '.join(seq)}**\n<@{player}>, select symbol {self.step + 1}."

    async def press(self, i, symbol):
        if i.user.id != self.crew[self.step % len(self.crew)]:
            return await i.response.send_message("Wait for your crew turn.", ephemeral=True)
        if symbol != self.sequence[self.step]:
            return await self.finish(i, "The vault sealed. The crew leaves empty-handed.")
        self.step += 1
        if self.step < len(self.sequence):
            return await i.response.edit_message(content=self.clue(), view=self)
        if self.depth == 2:
            return await self.cash(i)
        self.clear_items()
        self.votes = {}
        for action in ("Cash Out", "Go Deeper"):
            self.button(action, self.vote, action)
        await i.response.edit_message(content="Vote to collect 40 Embers each or risk them for 90. A tie cashes out.", view=self)

    async def vote(self, i, choice):
        if i.user.id not in self.crew or i.user.id in self.votes:
            return await i.response.send_message("One vote per crew member.", ephemeral=True)
        self.votes[i.user.id] = choice
        if len(self.votes) < len(self.crew):
            return await i.response.send_message("Vote recorded.", ephemeral=True)
        if list(self.votes.values()).count("Go Deeper") > len(self.crew) / 2:
            self.depth = 2
            return await self.puzzle(i)
        await self.cash(i)

    async def cash(self, i):
        amount = 40 if self.depth == 1 else 90
        paid = await award(self.message.id, self.ctx.guild.id, self.crew, amount)
        names = " ".join(f"<@{u}>" for u in paid)
        await self.finish(i, f"Vault cleared! {amount} Embers each for {names}." if paid else "Vault cleared! Everyone is on reward cooldown.")


class Arcade(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.words = set(Path(__file__).with_name("lexicon").joinpath("words.txt").read_text().split())
        self.rush_channels = set()

    async def challenge(self, ctx, opponent, game):
        if opponent == ctx.author or not await allowed(ctx, opponent):
            return await ctx.send("Choose another player with access to Echo.")
        await Match(ctx, opponent, game).send(f"{opponent.mention}, play {game} with {ctx.author.mention}?")

    @commands.command(aliases=["tictactoe"])
    async def ttt(self, ctx, opponent: discord.Member):
        """Challenge someone to tic-tac-toe."""
        await self.challenge(ctx, opponent, "Tic-Tac-Toe")

    @commands.command()
    async def rps(self, ctx, opponent: discord.Member):
        """Play rock paper scissors to two wins."""
        await self.challenge(ctx, opponent, "Rock Paper Scissors")

    @commands.command()
    async def wholesome(self, ctx):
        """Draw a small act of kindness."""
        panel = Kindness(ctx)
        await panel.send(panel.prompt)

    @commands.command()
    @commands.cooldown(1, 120, commands.BucketType.guild)
    async def heist(self, ctx):
        """Gather a crew for the Ember Vault."""
        if not await db.is_module_enabled(ctx.bot.db, ctx.guild.id, MODULE):
            return await ctx.send("The economy is disabled here.")
        panel = Vault(ctx)
        await panel.send(panel.roster())

    @heist.error
    async def heist_error(self, ctx, error):
        if isinstance(error, commands.CommandOnCooldown):
            return await ctx.send(f"The vault reopens in {int(error.retry_after)+1}s.")
        raise error

    @commands.command(usage="rush")
    async def words(self, ctx, mode="rush"):
        """Race to find words containing the given letters."""
        if mode.lower() != "rush":
            return await ctx.send("Use !words rush to play.")
        channel = ctx.channel.id
        if channel in self.rush_channels:
            return await ctx.send("Word Rush is already running here.")
        self.rush_channels.add(channel)
        scores = Counter()
        used = set()
        try:
            while True:
                cluster = random.choice(("str", "ing", "art", "est", "ate", "all", "ore", "and"))
                await ctx.send(f"Word Rush · Reply with a fresh word containing **{cluster.upper()}**. First to three wins. 30s!")
                def valid(m):
                    word = m.content.strip().lower()
                    return m.channel.id == channel and not m.author.bot and cluster in word and word in self.words and word not in used
                async with asyncio.timeout(30):
                    while True:
                        msg = await self.bot.wait_for("message", check=valid)
                        if await allowed(ctx, msg.author):
                            break
                used.add(msg.content.strip().lower())
                scores[msg.author.id] += 1
                if scores[msg.author.id] == 3:
                    return await ctx.send(f"{msg.author.mention} wins Word Rush!")
                await ctx.send(f"{msg.author.mention} scores ({scores[msg.author.id]}/3).")
        except TimeoutError:
            await ctx.send("Time is up. Word Rush closed.")
        finally:
            self.rush_channels.discard(channel)


async def setup(bot):
    await bot.add_cog(Arcade(bot))
