import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import aiosqlite
import discord
from discord.ext import commands

import db
from cogs.arcade import Match, SIGILS, VAULT_TIERS, Vault, award, vault_puzzle


class ArcadeTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_payout_and_hourly_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            async with aiosqlite.connect(path) as conn:
                await conn.executescript(db._SCHEMA)
            results = await asyncio.gather(*(award(10, 1, [1, 2], 40, path) for _ in range(2)))
            self.assertCountEqual(results, [[1, 2], []])
            self.assertEqual(await award(11, 1, [2, 3], 90, path), [3])
            async with aiosqlite.connect(path) as conn:
                rows = await conn.execute_fetchall("SELECT user_id,balance FROM economy_users ORDER BY user_id")
            self.assertEqual(rows, [(1, 40), (2, 40), (3, 90)])

    async def test_channel_cooldown_exemption_and_payout_reset(self):
        from cogs.admin import Admin
        from enums import Cooldown

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            async with aiosqlite.connect(path) as conn:
                conn.row_factory = aiosqlite.Row
                await conn.executescript(db._SCHEMA)
                ctx = SimpleNamespace(
                    guild=SimpleNamespace(id=1),
                    channel=SimpleNamespace(id=8, mention="<#8>"),
                    send=AsyncMock(),
                )
                cog = SimpleNamespace(bot=SimpleNamespace(db=conn))
                command = Admin.cooldown.callback
                await command(cog, ctx, "off", "rob", "here")
                self.assertTrue(await db.cooldown_exempt(conn, 1, Cooldown.ROB, 2, 8))
                self.assertFalse(await db.cooldown_exempt(conn, 1, Cooldown.ROB, 2, 9))
                await command(cog, ctx, "on", "rob", "here")
                self.assertFalse(await db.cooldown_exempt(conn, 1, Cooldown.ROB, 2, 8))

                self.assertEqual(await award(10, 1, [2], 40, path), [2])
                await command(cog, ctx, "reset", "heist-payout", "server")
                self.assertEqual(await award(10, 1, [2], 40, path), [])
                self.assertEqual(await award(11, 1, [2], 40, path), [2])

    async def test_vault_requires_second_player(self):
        host = SimpleNamespace(id=1)
        panel = Vault(SimpleNamespace(author=host))
        interaction = SimpleNamespace(user=host, response=AsyncMock())
        await panel.lobby(interaction, "Start")
        interaction.response.send_message.assert_awaited_once()
        panel.crew.append(2)
        await panel.lobby(interaction, "Start")
        self.assertEqual(len(panel.sequence), 4)
        await panel.press(interaction, panel.sequence[0])
        await panel.press(interaction, panel.sequence[1])
        self.assertEqual(panel.step, 1)

    async def test_vault_cipher_and_payout_ladder(self):
        for depth, (_, amount, length, count) in enumerate(VAULT_TIERS):
            self.assertEqual(amount, (100_000, 250_000, 750_000, 1_500_000, 3_000_000)[depth])
            alphabet = list(reversed(SIGILS[-count:]))
            clue = [alphabet[n % count] for n in range(length)]
            with patch("cogs.arcade.random.choices", return_value=clue):
                raw, _, answer = vault_puzzle(depth, 2, alphabet)
            self.assertEqual(raw, clue)
            expected = (
                clue,
                clue[::-1],
                clue[::2] + clue[1::2],
                [symbol for n in range(length // 2) for symbol in (clue[n], clue[-n - 1])],
                [alphabet[(alphabet.index(symbol) + 1) % count] for symbol in clue[::-1]],
            )
            self.assertEqual(answer, expected[depth])

    async def test_ttt_turns_and_win(self):
        a, b = (SimpleNamespace(id=n, mention=str(n)) for n in (1, 2))
        match = Match(SimpleNamespace(author=a), b, "Tic-Tac-Toe")
        interaction = SimpleNamespace(user=b, response=AsyncMock())
        await match.answer(interaction, True)
        self.assertTrue(all(b.label == "\u200b" and b.emoji is None for b in match.children))
        self.assertIn("Your turn", interaction.response.edit_message.await_args.kwargs["embed"].description)
        await match.move(interaction, 0)
        self.assertFalse(any(match.board))
        for user, pos in [(a, 0), (b, 3), (a, 1), (b, 4), (a, 2)]:
            interaction.user = user
            await match.move(interaction, pos)
        tiles, rematch = match.children[:9], match.children[9]
        self.assertTrue(all(tile.disabled for tile in tiles))
        self.assertEqual([str(tile.emoji) for tile in tiles[:3]], [match.board[0]] * 3)
        self.assertNotEqual(tiles[0].emoji, tiles[3].emoji)
        self.assertEqual(rematch.label, "Rematch")

    async def test_connect_four_clears_board_after_a_win(self):
        red, yellow = (SimpleNamespace(id=n, mention=f"<@{n}>") for n in (1, 2))
        match = Match(SimpleNamespace(author=red), yellow, "Connect Four")
        interaction = SimpleNamespace(user=yellow, response=AsyncMock())
        await match.answer(interaction, True)
        self.assertEqual([button.label for button in match.children], list("1234567"))
        self.assertIn("🟥 <@1>   ·   🟨 <@2>", interaction.response.edit_message.await_args.kwargs["embed"].description)
        for player, column in [(red, 0), (yellow, 1)] * 3 + [(red, 0)]:
            interaction.user = player
            await match.drop(interaction, column)
        self.assertEqual([button.label for button in match.children], ["Rematch"])
        self.assertEqual(interaction.response.edit_message.await_args.kwargs["embed"].description, "**<@1> wins!**")

    async def test_extensions_and_help(self):
        async with commands.Bot(command_prefix="!", intents=discord.Intents.none(), help_command=None) as bot:
            for module in ("whispers", "sticky", "economy_xp", "economy_wallet", "economy_games",
                           "economy_shop", "admin", "admin_help", "arcade", "leaderboards"):
                await bot.load_extension(f"cogs.{module}")
            for name in ("heist", "ttt", "rps", "words", "wholesome", "echo"):
                self.assertIsNotNone(bot.get_command(name))
            self.assertIsNotNone(bot.get_command("cooldown"))
            for removed in ("giveembers", "gae", "ge"):
                self.assertIsNone(bot.get_command(removed))
            self.assertIn("string", bot.get_cog("Arcade").dictionary)
            bot.db = await aiosqlite.connect(":memory:")
            self.addAsyncCleanup(bot.db.close)
            await bot.db.executescript(db._SCHEMA)
            ctx = SimpleNamespace(author=SimpleNamespace(id=1), guild=SimpleNamespace(owner_id=2),
                                  bot=bot, command=None, send=AsyncMock())
            help_cmd = bot.get_command("echo")
            await help_cmd.callback(help_cmd.cog, ctx, page="Games")
            sent = ctx.send.await_args.kwargs
            self.assertIn("!ttt", sent["embed"].description)
            self.assertNotIn("Admin", sent["view"].pages)
            await help_cmd.callback(help_cmd.cog, ctx, page="heist")
            self.assertIn("right to left", ctx.send.await_args.kwargs["embed"].description)

