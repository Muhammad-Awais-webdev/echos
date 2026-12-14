"""Discord party games. Word Rush uses the public-domain dwyl/english-words list."""
import asyncio
import math
import random
from collections import Counter
from copy import copy
from pathlib import Path

import aiosqlite
import discord
from discord.ext import commands

import db
from .economy_utils import CD, DM, FD, HS, MODULE, RB, WB, WC, WS, YS
from .kindness_prompts import next_prompt
from .word_clusters import ClusterDeck
from .economy_utils import progress_bar

LINES = ((0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6))
SIGILS = (
    "Ψ", "Ω", "ξ", "ζ", "Ϟ", "Ϡ", "Ϙ", "Ͼ",
    "⌘", "⟐", "⧉", "⧖", "⨁", "⨳", "⋈", "⋔",
    "ℵ", "℘", "℥", "∮", "∰", "⟡", "⫷", "⫸",
    "♆", "♄", "♅", "⚚", "✧", "✶", "✺", "※",
)
VAULT_TIERS = (
    ("Outer Seal", 100_000, 4, 4),
    ("Mirror Seal", 250_000, 6, 5),
    ("Interleaved Seal", 750_000, 8, 6),
    ("Shifting Seal", 1_500_000, 10, 7),
    ("Cipher Seal", 3_000_000, 12, 8),
)


def vault_puzzle(depth, crew_size, alphabet):
    """Return the raw clue, its instructions, and the required button sequence."""
    _, _, length, _ = VAULT_TIERS[depth]
    clue = random.choices(alphabet, k=max(length, crew_size))
    if depth == 0:
        return clue, "Read left to right.", clue
    if depth == 1:
        return clue, "Read right to left.", clue[::-1]
    if depth == 2:
        return clue, "Read odd positions first (1, 3, 5 …), then even positions (2, 4, 6 …).", clue[::2] + clue[1::2]
    if depth == 3:
        middle = len(clue) // 2
        pairs = zip(clue[:middle], reversed(clue[middle:]))
        answer = [symbol for pair in pairs for symbol in pair]
        return clue, "Alternate from the outside in: leftmost, rightmost, second from left, second from right, and so on.", answer
    shifted = alphabet[1:] + alphabet[:1]
    cipher = dict(zip(alphabet, shifted))
    key = " · ".join(f"{before} → {after}" for before, after in cipher.items())
    return clue, f"Read right to left, replacing every symbol using this key.\n`{key}`", [cipher[symbol] for symbol in reversed(clue)]
MARKS = (RB, WC)
CONNECT_MARKS = ("🟥", "🟨")
ICONS = {
    "Tic-Tac-Toe": RB, "Connect Four": WC, "Rock Paper Scissors": DM,
    "Kindness": WB, "Ember Vault": FD, "Word Rush": YS, "Word Survival": CD,
    "Longest Word": HS,
}
BUTTON_ICONS = {
    "Accept": YS, "Decline": WS, "Rematch": HS, "Another idea": WB,
    "I did it": YS, "Dismiss": WS, "Join": WB, "Leave": WS,
    "Start": HS, "Cancel": WS, "Cash Out": FD, "Go Deeper": DM,
    "Rock": "🪨", "Paper": "📜", "Scissors": "✂️",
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
            for col in range(7):
                self.button(str(col + 1), self.drop, col, col // 4, bool(self.board[col]))
            prompt = f"{self.legend(CONNECT_MARKS)}\n\n{self.grid()}\n**Your turn**\n{self.players[self.turn].mention}, choose a column."
        else:
            for choice in ("Rock", "Paper", "Scissors"):
                self.button(choice, self.choose, choice)
            prompt = f"{result}\n\n**Choose your move**\nBoth picks stay hidden until the reveal. First to two wins.".strip()
        await self.update(i, prompt)

    def legend(self, marks=MARKS):
        return "   ·   ".join(f"{mark} {player.mention}" for mark, player in zip(marks, self.players))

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
        return "\n".join(["1️⃣2️⃣3️⃣4️⃣5️⃣6️⃣7️⃣", *rows])

    async def drop(self, i, col):
        if i.user != self.players[self.turn] or self.board[col]:
            return await i.response.send_message("Wait for your turn and choose an open column.", ephemeral=True)
        row = next(r for r in range(5, -1, -1) if not self.board[r * 7 + col])
        mark = CONNECT_MARKS[self.turn]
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
                return await self.end_match(i, f"**{i.user.mention} wins!**")
        if all(self.board):
            return await self.end_match(i, "The board is full. Draw!")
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
        self.prompt = next_prompt()
        for action in ("Another idea", "I did it", "Dismiss"):
            self.button(action, self.respond, action)

    async def respond(self, i, action):
        if i.user != self.ctx.author:
            return await i.response.send_message("Use !wholesome for your own prompt.", ephemeral=True)
        if action == "Another idea":
            self.prompt = next_prompt(self.prompt)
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
        self.depth = 0
        for action in ("Join", "Leave", "Start", "Cancel"):
            self.button(action, self.lobby, action)

    def roster(self):
        return "**Gather your crew**\n2–5 players · One payout per player per hour\n**100,000–3,000,000 Embers per eligible player**\n\n" + " ".join(f"<@{u}>" for u in self.crew)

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
        alphabet = random.sample(SIGILS, VAULT_TIERS[self.depth][3])
        self.raw_clue, self.instructions, self.sequence = vault_puzzle(self.depth, len(self.crew), alphabet)
        for index, symbol in enumerate(alphabet):
            self.button(symbol, self.press, symbol, row=index // 4)
        await self.update(i, self.clue())

    def clue(self):
        name, amount, _, _ = VAULT_TIERS[self.depth]
        player = self.crew[self.step % len(self.crew)]
        return (
            f"**{self.depth + 1}/{len(VAULT_TIERS)} · {name}**\n"
            f"Clear this seal for **{amount:,} Embers each**.\n\n"
            f"{self.instructions}\n`{'  '.join(self.raw_clue)}`\n\n"
            f"<@{player}>, choose symbol **{self.step + 1}/{len(self.sequence)}**."
        )

    async def press(self, i, symbol):
        if i.user.id != self.crew[self.step % len(self.crew)]:
            return await i.response.send_message("Wait for your crew turn.", ephemeral=True)
        if symbol != self.sequence[self.step]:
            return await self.finish(i, "The vault sealed. The crew leaves empty-handed.")
        self.step += 1
        if self.step < len(self.sequence):
            return await self.update(i, self.clue())
        if self.depth == len(VAULT_TIERS) - 1:
            return await self.cash(i)
        self.clear_items()
        self.votes = {}
        for action in ("Cash Out", "Go Deeper"):
            self.button(action, self.vote, action)
        await self.update(i, self.vote_prompt())

    def vote_prompt(self):
        current = VAULT_TIERS[self.depth][1]
        next_payout = VAULT_TIERS[self.depth + 1][1]
        return (
            f"**Seal cleared · {len(self.votes)}/{len(self.crew)} votes**\n"
            f"**Cash Out** for {current:,} Embers each, or **Go Deeper** for a shot at {next_payout:,} each.\n"
            "Going deeper risks the current payout. A tie cashes out."
        )

    async def vote(self, i, choice):
        if i.user.id not in self.crew or i.user.id in self.votes:
            return await i.response.send_message("One vote per crew member.", ephemeral=True)
        self.votes[i.user.id] = choice
        if len(self.votes) < len(self.crew):
            return await self.update(i, self.vote_prompt())
        if list(self.votes.values()).count("Go Deeper") > len(self.crew) / 2:
            self.depth += 1
            return await self.puzzle(i)
        await self.cash(i)

    async def cash(self, i):
        amount = VAULT_TIERS[self.depth][1]
        await i.response.defer()
        paid = await award(self.message.id, self.ctx.guild.id, self.crew, amount)
        names = " ".join(f"<@{u}>" for u in paid)
        result = f"**{amount:,} Embers each** for {names}." if paid else "Everyone is on reward cooldown."
        if paid and len(paid) < len(self.crew):
            result += "\nCrew members still on cooldown did not receive a payout."
        self.stop()
        await i.edit_original_response(embed=game_embed(self.title, f"**Vault cleared!**\n{result}"), view=None)


class LongestRound(Panel):
    title = "Longest Word"
    duration = 20

    def __init__(self, ctx, dictionary, cluster):
        super().__init__(ctx, timeout=None)
        self.cluster = cluster
        self.dictionary = dictionary
        self.answers = {}

    async def play(self):
        loop = asyncio.get_running_loop()
        entries = asyncio.Queue()
        deadline = 0

        async def record(message):
            word = message.content.strip().lower()
            if (
                loop.time() < deadline
                and message.channel.id == self.ctx.channel.id
                and not message.author.bot
                and self.cluster in word
                and word in self.dictionary
            ):
                entries.put_nowait((message, word))

        self.ctx.bot.add_listener(record, "on_message")
        try:
            await self.send(
                f"**The challenge**\nType a valid word containing **{self.cluster.upper()}** directly in this channel.\n"
                "Echo reacts to confirm your entry. You have **20 seconds**."
            )
            deadline = loop.time() + self.duration
            while not entries.empty() or loop.time() < deadline:
                if entries.empty():
                    try:
                        async with asyncio.timeout_at(deadline):
                            message, word = await entries.get()
                    except TimeoutError:
                        break
                else:
                    message, word = entries.get_nowait()
                if not await allowed(self.ctx, message.author):
                    continue
                previous = self.answers.get(message.author.id, "")
                self.answers[message.author.id] = max(previous, word, key=len)
                try:
                    await message.add_reaction(discord.PartialEmoji.from_str(YS))
                except discord.HTTPException:
                    try:
                        await message.add_reaction("✅")
                    except discord.HTTPException:
                        pass
        finally:
            self.ctx.bot.remove_listener(record, "on_message")
            self.stop()
        best = max(map(len, self.answers.values()), default=0)
        winners = [f"<@{uid}> — {word}" for uid, word in self.answers.items() if len(word) == best]
        await self.message.edit(embed=game_embed(self.title, "Round closed."), view=None)
        for n in range(0, max(len(winners), 1), 15):
            results = "\n".join(winners[n:n + 15]) or "No qualifying entries."
            await self.ctx.send(embed=game_embed(self.title, f"**Results**\n{results}"))


def countdown_bar(remaining, duration):
    seconds = max(0, min(duration, math.ceil(remaining)))
    return f"{progress_bar(seconds, duration, length=20)} **{seconds}s**"


class SurvivalLobby(Panel):
    title = "Word Survival"
    duration = 20

    def __init__(self, ctx):
        super().__init__(ctx, timeout=None)
        self.players = [ctx.author.id]
        self.deadline = float("inf")
        self.button("Join", self.join)

    async def join(self, i, _):
        if asyncio.get_running_loop().time() >= self.deadline:
            return await i.response.send_message("The lobby has closed.", ephemeral=True)
        if i.user.id not in self.players and len(self.players) < 8:
            self.players.append(i.user.id)
        await self.update(i, self.timed_roster(self.deadline - asyncio.get_running_loop().time()))

    def roster(self):
        return "**Gather your players**\nJoin within 20s (2–8 players).\n" + " ".join(f"<@{u}>" for u in self.players)

    def timed_roster(self, seconds):
        return f"{self.roster()}\n\n{countdown_bar(seconds, self.duration)}"


class Arcade(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.dictionary = set(Path(__file__).with_name("lexicon").joinpath("words.txt").read_text().split())
        self.cluster_deck = ClusterDeck(self.dictionary)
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
        loop = asyncio.get_running_loop()
        lobby.deadline = loop.time() + lobby.duration
        await lobby.send(lobby.timed_roster(lobby.duration))
        try:
            while (remaining := lobby.deadline - loop.time()) > 1:
                await asyncio.sleep(1)
                async with lobby.lock:
                    await lobby.message.edit(
                        embed=game_embed(lobby.title, lobby.timed_roster(lobby.deadline - loop.time())),
                        view=lobby,
                    )
            await asyncio.sleep(max(0, lobby.deadline - loop.time()))
        finally:
            lobby.stop()
        async with lobby.lock:
            players = lobby.players.copy()
            status = "Each player has two lives." if len(players) >= 2 else "Word Survival needs two players."
            await lobby.message.edit(embed=game_embed(lobby.title, status), view=None)
        if len(players) < 2:
            return

        lives = dict.fromkeys(players, 2)
        used = set()
        duration = 15
        while len(players) > 1:
            user = players.pop(0)
            cluster = self.cluster_deck.next(ctx.channel.id)
            prompt = f"**Your turn**\n<@{user}>, give a fresh word containing **{cluster.upper()}**."
            turn_message = await ctx.send(
                content=f"<@{user}>", embed=game_embed(lobby.title, f"{prompt}\n\n{countdown_bar(duration, duration)}")
            )
            deadline = loop.time() + duration

            def valid(message):
                word = message.content.strip().lower()
                return (
                    loop.time() < deadline and message.channel.id == ctx.channel.id and message.author.id == user
                    and cluster in word and word in self.dictionary and word not in used
                )

            async def wait_for_word():
                try:
                    async with asyncio.timeout_at(deadline):
                        while True:
                            message = await self.bot.wait_for("message", check=valid)
                            if await allowed(ctx, message.author):
                                return message.content.strip().lower()
                except TimeoutError:
                    return None

            word_task = asyncio.create_task(wait_for_word())
            try:
                while not word_task.done():
                    await asyncio.wait({word_task}, timeout=1)
                    if not word_task.done():
                        timer = countdown_bar(deadline - loop.time(), duration)
                        await turn_message.edit(embed=game_embed(lobby.title, f"{prompt}\n\n{timer}"))
                word = await word_task
            finally:
                if not word_task.done():
                    word_task.cancel()
                    await asyncio.gather(word_task, return_exceptions=True)
            if word is None:
                lives[user] -= 1
                outcome = f"{countdown_bar(0, duration)} · <@{user}> has **{lives[user]}** lives left."
            else:
                used.add(word)
                outcome = f"{YS} <@{user}> survived with **{word}**."
            await turn_message.edit(embed=game_embed(lobby.title, outcome))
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
                return await LongestRound(ctx, self.dictionary, self.cluster_deck.next(channel)).play()
            if mode == "survival":
                return await self.survival(ctx)
            while True:
                cluster = self.cluster_deck.next(channel)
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
