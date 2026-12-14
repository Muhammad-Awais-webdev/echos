import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from discord.ext import commands

import aiosqlite

import db
from cogs import familiars as shop
from cogs.economy_shop import ART, Catalogue, ReliquaryShop, catalogue_pages, detail, send_card
from enums import Cooldown


class FamiliarTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.object(db, "DB_PATH", str(Path(folder.name) / "echo.db")))
        self.conn = await aiosqlite.connect(db.DB_PATH)
        self.addAsyncCleanup(self.conn.close)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.executescript(db._SCHEMA)
        self.owner = (1, 7)
        self.user = await db.get_user(self.conn, *self.owner)
        self.user["balance"] = 1_000_000
        await db.save_user(self.conn, self.user)

    async def test_purchase_hatch_equip_and_claim(self):
        await shop.purchase(self.owner, "moss")
        with patch.object(shop.random, "choices", return_value=["fox"]):
            result = await asyncio.gather(*(shop.hatch(self.owner, "moss") for _ in range(2)),
                                          return_exceptions=True)
        self.assertIn(("fox", True), result)
        self.assertEqual(sum(isinstance(r, ValueError) for r in result), 1)
        with self.assertRaises(ValueError):
            await shop.equip(self.owner, "dragon")
        await shop.purchase(self.owner, "dawn")
        await shop.purchase(self.owner, "dawn")
        amount, balance, effects = await shop.claim(self.owner, Cooldown.DAILY, 10000)
        self.assertEqual(amount, 23_000)
        self.assertEqual(balance, 1_000_000 - shop.SHOP["moss"].price - 2 * shop.SHOP["dawn"].price + amount)
        self.assertIn("Ember Fox", effects)
        with self.assertRaises(ValueError):
            await shop.claim(self.owner, Cooldown.DAILY, 10000)
        self.user["xp"] += 5
        await db.save_user(self.conn, self.user)
        self.assertEqual(self.user["balance"], balance)
        rows = await shop.inventory(self.conn, self.owner)
        self.assertIn(("dawn", 1, 0), [tuple(row) for row in rows])
        self.assertEqual(await shop.inventory(self.conn, (2, 7)), [])

    async def test_luck_spent_on_valid_games_only(self):
        await shop.purchase(self.owner, "brooch")
        for game in ("coinflip", "slots"):
            with self.assertRaises(ValueError):
                await shop.play(self.owner, game, "2000000")
            with patch.object(shop, "roll", side_effect=[("lose", -1), ("win", 1)]), patch.object(shop.random, "randrange", return_value=0):
                bet, face, delta, balance, multiplier, chance, rerolled = await shop.play(self.owner, game, "500")
            self.assertEqual((bet, face, delta, chance, rerolled), (500, "win", 500, 25, True))
        await shop.purchase(self.owner, "glass")
        self.assertEqual((await shop.claim(self.owner, Cooldown.WORK, 1500))[0], 3000)
        rows = await shop.inventory(self.conn, self.owner)
        self.assertEqual([tuple(row) for row in rows], [("brooch", 3, 0)])

    async def test_egg_rates_and_art(self):
        for weights in shop.EGGS.values():
            self.assertEqual(sum(weights.values()), 100)
            self.assertEqual(set(weights), set(shop.PETS))
        for key in (*shop.SHOP, *shop.PETS):
            send = AsyncMock()
            await send_card(send, detail(key), art=key)
            payload = send.await_args.kwargs
            self.assertEqual(payload["embed"].thumbnail.url, f"attachment://{key}.jpg")
            with (ART / f"{key}.jpg").open("rb") as image:
                self.assertEqual(image.read(2), b"\xff\xd8")

    async def test_shop_card_falls_back_if_discord_rejects_attachments(self):
        response = SimpleNamespace(status=403, reason="Forbidden")
        denied = discord.Forbidden(response, {"code": 50013, "message": "Missing Permissions"})
        send = AsyncMock(side_effect=[denied, None])
        await send_card(send, detail("moss"), art="moss")
        payload = send.await_args.kwargs
        self.assertNotIn("file", payload)
        self.assertIsNone(payload["embed"].thumbnail.url)
        self.assertIn("Hatch odds", payload["embed"].fields[-1].name)

    async def test_shop_card_falls_back_to_text_without_embed_permission(self):
        response = SimpleNamespace(status=403, reason="Forbidden")
        denied = discord.Forbidden(response, {"code": 50013, "message": "Missing Permissions"})
        send = AsyncMock(side_effect=[denied, denied, None])
        await send_card(send, detail("dawn"), art="dawn")
        self.assertIn("!bind dawn", send.await_args.args[0])
        self.assertNotIn("embed", send.await_args.kwargs)

    async def test_shop_errors_log_detail_and_send_only_a_reference(self):
        ctx = SimpleNamespace(message=SimpleNamespace(id=42), send=AsyncMock())
        with self.assertLogs("cogs.economy_shop", level="ERROR") as logs:
            await ReliquaryShop.relics_error(
                None, ctx, commands.CommandInvokeError(RuntimeError("internal error detail"))
            )
        self.assertIn("ref=42", logs.output[0])
        self.assertIn("internal error detail", logs.output[0])
        self.assertIn("42", ctx.send.await_args.args[0])
        self.assertNotIn("internal error detail", ctx.send.await_args.args[0])

    async def test_catalogue_swaps_rows_and_art_on_next_and_previous(self):
        pages = catalogue_pages(SimpleNamespace(), [])
        catalogue = Catalogue(7, pages)
        send = AsyncMock()
        await catalogue.deliver(send)
        container = catalogue.children[0]
        self.assertEqual([section.accessory.media.url for section in container.children
                          if isinstance(section, discord.ui.Section)],
                         ["attachment://brooch.jpg", "attachment://dawn.jpg", "attachment://glass.jpg"])
        previous, next_page = container.children[-1].children
        self.assertTrue(previous.disabled)
        self.assertFalse(next_page.disabled)
        interaction = SimpleNamespace(user=SimpleNamespace(id=7), response=AsyncMock())
        await next_page.callback(interaction)
        self.assertEqual(catalogue.page, 1)
        files = interaction.response.edit_message.await_args.kwargs["attachments"]
        self.assertEqual([file.filename for file in files], ["moss.jpg", "astral.jpg"])
        previous, next_page = catalogue.children[0].children[-1].children
        self.assertFalse(previous.disabled)
        self.assertTrue(next_page.disabled)
        await previous.callback(interaction)
        self.assertEqual(catalogue.page, 0)

    async def test_catalogue_preserves_item_rows_when_upload_is_forbidden(self):
        response = SimpleNamespace(status=403, reason="Forbidden")
        denied = discord.Forbidden(response, {"code": 50013, "message": "Missing Permissions"})
        send = AsyncMock(side_effect=[denied, None])
        catalogue = Catalogue(7, catalogue_pages(SimpleNamespace(), []))
        await catalogue.deliver(send)
        self.assertEqual(send.await_args.kwargs["files"], [])
        self.assertTrue(any(isinstance(item, discord.ui.TextDisplay) and "!bind brooch" in item.content
                            for item in catalogue.children[0].children))
