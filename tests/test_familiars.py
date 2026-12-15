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
from cogs.economy_shop import ART_URL, Catalogue, ReliquaryShop, catalogue_pages, detail, familiar_pages, send_card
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
        expected_pools = {"moss": {"moth", "fox", "owl"}, "astral": {"fox", "owl", "dragon"}}
        for egg, weights in shop.EGGS.items():
            self.assertEqual(sum(weights.values()), 100)
            self.assertEqual(set(weights), expected_pools[egg])
            for pet_key, pet in shop.PETS.items():
                self.assertEqual(pet.name in shop.SHOP[egg].effect, pet_key in weights)
                self.assertEqual(pet.name in shop.hatch_odds(egg), pet_key in weights)
        for key in (*shop.SHOP, *shop.PETS):
            send = AsyncMock()
            await send_card(send, detail(key), art=key)
            payload = send.await_args.kwargs
            self.assertEqual(payload["embed"].thumbnail.url, f"{ART_URL}/{key}.jpg")
            self.assertNotIn("file", payload)

    async def test_hatch_card_uses_full_hosted_art(self):
        send = AsyncMock()
        await send_card(send, detail("owl"), art="owl", full_image=True)
        self.assertEqual(send.await_args.kwargs["embed"].image.url, f"{ART_URL}/owl.jpg")
        self.assertNotIn("file", send.await_args.kwargs)

    async def test_shop_card_falls_back_to_text_without_embed_permission(self):
        response = SimpleNamespace(status=403, reason="Forbidden")
        denied = discord.Forbidden(response, {"code": 50013, "message": "Missing Permissions"})
        send = AsyncMock(side_effect=[denied, None])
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

    async def test_catalogue_keeps_thumbnails_as_pages_change_without_uploads(self):
        catalogue = Catalogue(7, catalogue_pages(SimpleNamespace(), []))
        catalogue.render()
        container = catalogue.children[0]
        images = [section.accessory.media.url for section in container.children
                  if isinstance(section, discord.ui.Section)]
        self.assertEqual([url.rsplit("/", 1)[-1] for url in images], ["brooch.jpg", "dawn.jpg", "glass.jpg"])
        self.assertTrue(all(url.startswith("https://") for url in images))
        previous, next_page = container.children[-1].children
        self.assertTrue(previous.disabled)
        self.assertFalse(next_page.disabled)
        interaction = SimpleNamespace(user=SimpleNamespace(id=7), response=AsyncMock())
        await next_page.callback(interaction)
        self.assertEqual(catalogue.page, 1)
        self.assertEqual(interaction.response.edit_message.await_args.kwargs, {"view": catalogue})
        container = catalogue.children[0]
        images = [section.accessory.media.url for section in container.children
                  if isinstance(section, discord.ui.Section)]
        self.assertEqual([url.rsplit("/", 1)[-1] for url in images], ["moss.jpg", "astral.jpg"])
        self.assertTrue(all(url.startswith("https://") for url in images))
        previous, next_page = container.children[-1].children
        self.assertFalse(previous.disabled)
        self.assertTrue(next_page.disabled)
        await previous.callback(interaction)
        self.assertEqual(catalogue.page, 0)

    async def test_shop_and_familiar_pages_show_owned_and_missing_items(self):
        stock = [("brooch", 3, 0), ("owl", 1, 1), ("fox", 2, 0)]
        powers = catalogue_pages(None, [], stock)[0][1]
        self.assertIn("Owned · 3 charges", powers[0][1])
        self.assertIn("Not owned", powers[1][1])
        rows = {key: description for _, description, key in familiar_pages(stock)[0][1]}
        self.assertIn("Owned ×1 · Equipped", rows["owl"])
        self.assertIn("!pet fox", rows["fox"])
        self.assertIn("Not hatched** · Hatches from Astral Egg", rows["dragon"])
        self.assertIn("Not hatched** · Hatches from Moss Egg", rows["moth"])
        unhatched = {key: description for _, description, key in familiar_pages(())[0][1]}
        self.assertIn("Hatches from Moss Egg or Astral Egg", unhatched["owl"])
