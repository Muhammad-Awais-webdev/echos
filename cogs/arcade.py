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
from .economy_utils import CD, DM, FD, HS, MODULE, RB, WB, WC, WS, YS

PROMPTS = (
    "Tell someone one specific thing you appreciated this week.",
    "Send a friend a song that reminded you of them.",
    "Thank someone who usually works behind the scenes.",
    "Leave an encouraging comment on something someone made.",
    "Offer to take one small chore off someone's plate.",
    "Check in with someone you haven't heard from lately.",
)
LINES = ((0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6))
CLUSTERS = ("str", "ing", "art", "est", "ate", "all", "ore", "and")
SIGILS = ("Crystal", "Star", "Candle", "Butterfly")
MARKS = (RB, WC)
COLUMNS = (CD, HS, FD, WB, DM, YS, WS)
ICONS = {
    "Tic-Tac-Toe": RB, "Connect Four": WC, "Rock Paper Scissors": DM,
    "Kindness": WB, "Ember Vault": FD, "Word Rush": YS, "Word Survival": CD,
    "Longest Word": HS,
}
BUTTON_ICONS = {
    "Accept": YS, "Decline": WS, "Rematch": HS, "Another idea": WB,
    "I did it": YS, "Dismiss": WS, "Join": WB, "Leave": WS,
    "Start": HS, "Cancel": WS, "Cash Out": FD, "Go Deeper": DM,
    "Crystal": WC, "Star": HS, "Candle": CD, "Butterfly": RB,
    "Rock": "🪨", "Paper": "📜", "Scissors": "✂️", "Submit word": CD,
}


def game_embed(title, description):
    return discord.Embed(
        title=f"{ICONS.get(title, HS)} {title}",
        description=description,
        color=discord.Color.from_rgb(208, 208, 208),
    )


async def allowed(ctx, member):
    participant = copy(ctx)
    participant.author = member
    return not member.bot and await ctx.bot.can_run(participant)


class Panel(discord.ui.View):
    title = "Echo Games"

    def __init__(self, ctx, timeout=90):
        super().__init__(timeout=timeout)
        self.ctx = ctx
        self.lock = asyncio.Lock()
        self.message = None

    async def send(self, content, *, mention=None):
        self.message = await self.ctx.send(content=mention, embed=game_embed(self.title, content), view=self)

    def button(self, label, handler, value=None, row=None, disabled=False, emoji=None):
        button = discord.ui.Button(label=label, emoji=emoji or BUTTON_ICONS.get(label), row=row, disabled=disabled)

        async def click(i):
            if not await allowed(self.ctx, i.user):
                return await i.response.send_message("Access required.", ephemeral=True)
            async with self.lock:
                if self.is_finished() or button not in self.children:
                    return await i.response.send_message("This turn has ended.", ephemeral=True)
                await handler(i, value)
        button.callback = click
        self.add_item(button)

    async def update(self, i, description):
        await i.response.edit_message(content=None, embed=game_embed(self.title, description), view=self)

    async def finish(self, i, message):
        self.stop()
        await i.response.edit_message(content=None, embed=game_embed(self.title, message), view=None)

    async def on_timeout(self):
        async with self.lock:
            if self.message:
                try:
                    await self.message.edit(content=None, embed=game_embed(self.title, "Time is up. Start a new game to play again."), view=None)
                except discord.NotFound:
                    pass


class Match(Panel):
    def __init__(self, ctx, opponent, game):
        super().__init__(ctx)
        self.players = [ctx.author, opponent]
        self.title = game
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
        self.board = [""] * (42 if self.title == "Connect Four" else 9)
        self.turn = 0
        self.scores = Counter()
        self.choices = {}
        await self.render(i)

    async def render(self, i, result=""):
        self.clear_items()
        if self.title == "Tic-Tac-Toe":
            self.tiles()
            prompt = f"{self.legend()}\n\n**Your turn**\n{self.players[self.turn].mention}, choose an empty square."
        elif self.title == "Connect Four":
            for col, icon in enumerate(COLUMNS):
                self.button(None, self.drop, col, col // 4, bool(self.board[col]), emoji=icon)
            prompt = f"{self.legend()}\n\n{self.grid()}\n**Your turn**\n{self.players[self.turn].mention}, choose a column."
        else:
            for choice in ("Rock", "Paper", "Scissors"):
                self.button(choice, self.choose, choice)
            prompt = f"{result}\n\n**Choose your move**\nBoth picks stay hidden until the reveal. First to two wins.".strip()
        await self.update(i, prompt)

    def legend(self):
        return "   ·   ".join(f"{mark} {player.mention}" for mark, player in zip(MARKS, self.players))

    def tiles(self, finished=False):
        for pos, mark in enumerate(self.board):
            self.button(None if mark else "\u200b", self.move, pos, pos // 3,
                        disabled=finished or bool(mark), emoji=mark or None)

    async def end_match(self, i, result):
        self.clear_items()
        if self.title == "Tic-Tac-Toe":
            self.tiles(finished=True)
        self.button("Rematch", self.rematch, row=3)
        await self.update(i, result)

    async def rematch(self, i, _):
        if i.user not in self.players:
            return await i.response.send_message("Players only.", ephemeral=True)
        self.players = [i.user, next(p for p in self.players if p != i.user)]
        self.invite()
        await self.update(i, f"{self.players[1].mention}, play again?")

    async def move(self, i, pos):
        if i.user != self.players[self.turn] or self.board[pos]:
            return await i.response.send_message("Wait for your turn.", ephemeral=True)
        mark = MARKS[self.turn]
        self.board[pos] = mark
        if any(all(self.board[p] == mark for p in line) for line in LINES):
            return await self.end_match(i, f"{i.user.mention} wins!")
        if all(self.board):
            return await self.end_match(i, "The board is full. Draw!")
        self.turn = 1 - self.turn
        await self.render(i)

    def grid(self):
        rows = ["".join(cell or "⬛" for cell in self.board[n:n+7]) for n in range(0, 42, 7)]
        return "\n".join(["".join(COLUMNS), *rows])

    async def drop(self, i, col):
        if i.user != self.players[self.turn] or self.board[col]:
            return await i.response.send_message("Wait for your turn and choose an open column.", ephemeral=True)
        row = next(r for r in range(5, -1, -1) if not self.board[r * 7 + col])
        mark = MARKS[self.turn]
        self.board[row * 7 + col] = mark
        for dr, dc in ((1, 0), (0, 1), (1, 1), (1, -1)):
            length = 1
            for direction in (-1, 1):
                r, c = row + dr * direction, col + dc * direction
                while 0 <= r < 6 and 0 <= c < 7 and self.board[r * 7 + c] == mark:
                    length += 1
                    r += dr * direction
                    c += dc * direction
            if length >= 4:
                return await self.end_match(i, f"{i.user.mention} wins!\n{self.grid()}")
        if all(self.board):
            return await self.end_match(i, f"Draw!\n{self.grid()}")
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
    title = "Kindness"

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
            return await self.update(i, f"**A little kindness**\n{self.prompt}")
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
    title = "Ember Vault"

    def __init__(self, ctx):
        super().__init__(ctx, timeout=60)
        self.crew = [ctx.author.id]
        self.depth = 1
        for action in ("Join", "Leave", "Start", "Cancel"):
            self.button(action, self.lobby, action)

    def roster(self):
        return "**Gather your crew**\n2–5 players · One reward per player per hour\n\n" + " ".join(f"<@{u}>" for u in self.crew)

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
        await self.update(i, self.roster())

    async def puzzle(self, i):
        self.clear_items()
        self.step = 0
        self.sequence = random.choices(SIGILS, k=len(self.crew) + self.depth - 1)
        for symbol in SIGILS:
            self.button(symbol, self.press, symbol)
        await self.update(i, self.clue())

    def clue(self):
        seq = self.sequence if self.depth == 1 else self.sequence[::-1]
        order = "left to right" if self.depth == 1 else "right to left"
        player = self.crew[self.step % len(self.crew)]
        return f"**Vault seal {self.depth}**\nRead {order}: {' · '.join(BUTTON_ICONS[s] for s in seq)}\n<@{player}>, select symbol {self.step + 1}."

    async def press(self, i, symbol):
        if i.user.id != self.crew[self.step % len(self.crew)]:
            return await i.response.send_message("Wait for your crew turn.", ephemeral=True)
        if symbol != self.sequence[self.step]:
            return await self.finish(i, "The vault sealed. The crew leaves empty-handed.")
        self.step += 1
        if self.step < len(self.sequence):
            return await self.update(i, self.clue())
        if self.depth == 2:
            return await self.cash(i)
        self.clear_items()
        self.votes = {}
        for action in ("Cash Out", "Go Deeper"):
            self.button(action, self.vote, action)
        await self.update(i, "Vote to collect 40 Embers each or risk them for 90. A tie cashes out.")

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


class WordEntry(discord.ui.Modal, title="Longest Word"):
    word = discord.ui.TextInput(label="Your word", max_length=64)

    def __init__(self, round_view):
        super().__init__(timeout=25)
        self.round_view = round_view

    async def on_submit(self, i):
        game = self.round_view
        word = self.word.value.strip().lower()
        if not await allowed(game.ctx, i.user):
            return await i.response.send_message("Access required.", ephemeral=True)
        if game.is_finished() or asyncio.get_running_loop().time() >= game.deadline:
            message = "This round has closed."
        elif game.cluster not in word or word not in game.dictionary:
            message = "Try a dictionary word containing the displayed letters."
        else:
            previous = game.answers.get(i.user.id, "")
            game.answers[i.user.id] = max((previous, word), key=len)
            message = "Your longest entry is saved."
        await i.response.send_message(message, ephemeral=True)


class LongestRound(Panel):
    title = "Longest Word"

    def __init__(self, ctx, dictionary):
        super().__init__(ctx, timeout=None)
        self.cluster = random.choice(CLUSTERS)
        self.dictionary = dictionary
        self.answers = {}
        self.deadline = asyncio.get_running_loop().time() + 20
        self.button("Submit word", self.submit)

    async def submit(self, i, _):
        await i.response.send_modal(WordEntry(self))

    async def play(self):
        await self.send(f"**The challenge**\nFind the longest word containing **{self.cluster.upper()}**. Submit privately within 20s.")
        try:
            await asyncio.sleep(max(0, self.deadline - asyncio.get_running_loop().time()))
        finally:
            self.stop()
        best = max(map(len, self.answers.values()), default=0)
        winners = [f"<@{uid}> — {word}" for uid, word in self.answers.items() if len(word) == best]
        await self.message.edit(embed=game_embed(self.title, "Round closed."), view=None)
        for n in range(0, max(len(winners), 1), 15):
            entries = "\n".join(winners[n:n + 15]) or "No qualifying entries."
            await self.ctx.send(embed=game_embed(self.title, f"**Results**\n{entries}"))


class SurvivalLobby(Panel):
    title = "Word Survival"

    def __init__(self, ctx):
        super().__init__(ctx, timeout=None)
        self.players = [ctx.author.id]
        self.button("Join", self.join)

    async def join(self, i, _):
        if i.user.id not in self.players and len(self.players) < 8:
            self.players.append(i.user.id)
        await self.update(i, self.roster())

    def roster(self):
        return "**Gather your players**\nJoin within 20s (2–8 players).\n" + " ".join(f"<@{u}>" for u in self.players)


class Arcade(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.dictionary = set(Path(__file__).with_name("lexicon").joinpath("words.txt").read_text().split())
        self.word_channels = set()

    async def challenge(self, ctx, opponent, game):
        if opponent == ctx.author or not await allowed(ctx, opponent):
            return await ctx.send(embed=game_embed(game, "Choose another player with access to Echo."))
        await Match(ctx, opponent, game).send(f"**Challenge**\n{ctx.author.mention} invited you to play.", mention=opponent.mention)

    @commands.command(aliases=["c4"])
    async def connect4(self, ctx, opponent: discord.Member):
        """Connect four discs in a row."""
        await self.challenge(ctx, opponent, "Connect Four")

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
        await panel.send(f"**A little kindness**\n{panel.prompt}")

    @commands.command()
    @commands.cooldown(1, 120, commands.BucketType.guild)
    async def heist(self, ctx):
        """Gather a crew for the Ember Vault."""
        if not await db.is_module_enabled(ctx.bot.db, ctx.guild.id, MODULE):
            return await ctx.send(embed=game_embed("Ember Vault", "The economy is disabled here."))
        panel = Vault(ctx)
        await panel.send(panel.roster())

    @heist.error
    async def heist_error(self, ctx, error):
        if isinstance(error, commands.CommandOnCooldown):
            return await ctx.send(embed=game_embed("Ember Vault", f"The vault reopens in {int(error.retry_after)+1}s."))
        raise error

    async def survival(self, ctx):
        lobby = SurvivalLobby(ctx)
        await lobby.send(lobby.roster())
        try:
            await asyncio.sleep(20)
        finally:
            lobby.stop()
        players = lobby.players.copy()
        if len(players) < 2:
            return await lobby.message.edit(embed=game_embed(lobby.title, "Word Survival needs two players."), view=None)
        await lobby.message.edit(embed=game_embed(lobby.title, "Word Survival started. Each player has two lives."), view=None)
        lives = dict.fromkeys(players, 2)
        used = set()
        while len(players) > 1:
            user = players.pop(0)
            cluster = random.choice(CLUSTERS)
            await ctx.send(content=f"<@{user}>", embed=game_embed("Word Survival", f"**Your turn**\nGive a fresh word containing **{cluster.upper()}** in 15s."))
            def valid(m):
                word = m.content.strip().lower()
                return (m.channel == ctx.channel and m.author.id == user and cluster in word
                        and word in self.dictionary and word not in used)
            try:
                async with asyncio.timeout(15):
                    while True:
                        message = await self.bot.wait_for("message", check=valid)
                        if await allowed(ctx, message.author):
                            used.add(message.content.strip().lower())
                            break
            except TimeoutError:
                lives[user] -= 1
                await ctx.send(embed=game_embed("Word Survival", f"<@{user}> has {lives[user]} lives left."))
            if lives[user]:
                players.append(user)
        await ctx.send(embed=game_embed("Word Survival", f"<@{players[0]}> wins Word Survival!"))

    @commands.command(usage="rush|longest|survival")
    async def words(self, ctx, mode="rush"):
        """Race to find words containing the given letters."""
        mode = mode.lower()
        if mode not in {"rush", "longest", "survival"}:
            return await ctx.send(embed=game_embed("Word Rush", "Choose !words rush, !words longest, or !words survival."))
        channel = ctx.channel.id
        if channel in self.word_channels:
            return await ctx.send(embed=game_embed("Word Rush", "A word game is already running here."))
        self.word_channels.add(channel)
        scores = Counter()
        used = set()
        try:
            if mode == "longest":
                return await LongestRound(ctx, self.dictionary).play()
            if mode == "survival":
                return await self.survival(ctx)
            while True:
                cluster = random.choice(CLUSTERS)
                await ctx.send(embed=game_embed("Word Rush", f"**Letter rush**\nReply with a fresh word containing **{cluster.upper()}**. First to three wins. 30s!"))
                def valid(m):
                    word = m.content.strip().lower()
                    return m.channel.id == channel and not m.author.bot and cluster in word and word in self.dictionary and word not in used
                async with asyncio.timeout(30):
                    while True:
                        msg = await self.bot.wait_for("message", check=valid)
                        if await allowed(ctx, msg.author):
                            break
                used.add(msg.content.strip().lower())
                scores[msg.author.id] += 1
                if scores[msg.author.id] == 3:
                    return await ctx.send(embed=game_embed("Word Rush", f"{msg.author.mention} wins Word Rush!"))
                await ctx.send(embed=game_embed("Word Rush", f"{msg.author.mention} scores ({scores[msg.author.id]}/3)."))
        except TimeoutError:
            await ctx.send(embed=game_embed("Word Rush", "Time is up. Word Rush closed."))
        finally:
            self.word_channels.discard(channel)


async def setup(bot):
    await bot.add_cog(Arcade(bot))
