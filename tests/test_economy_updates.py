import unittest
import asyncio
from types import SimpleNamespace
import aiosqlite
import random
from unittest.mock import patch, MagicMock

import db as database
from cogs.economy_wallet import EssenceWallet, PROTECTED_USERS

class MockMember:
    def __init__(self, id, display_name, bot=False):
        self.id = id
        self.display_name = display_name
        self.bot = bot
        self.roles = []

class MockGuild:
    def __init__(self, id):
        self.id = id

    def get_member(self, user_id):
        return None

class MockBot:
    def __init__(self, db):
        self.db = db

class MockContext:
    def __init__(self, author, guild, bot):
        self.author = author
        self.guild = guild
        self.bot = bot
        self.channel = SimpleNamespace(id=10)
        self.sent_messages = []
        self.sent_embeds = []

    async def send(self, *args, **kwargs):
        content = args[0] if args else kwargs.get("content")
        embed = kwargs.get("embed")
        if content:
            self.sent_messages.append(content)
        if embed:
            self.sent_embeds.append(embed)
        
        class MockSentMessage:
            async def delete(self, delay=None):
                pass
        return MockSentMessage()

class TestEconomyUpdates(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # 1. Setup in-memory sqlite db and run schema
        self.db = await aiosqlite.connect(":memory:")
        self.db.row_factory = aiosqlite.Row
        await self.db.executescript(database._SCHEMA)
        await self.db.commit()

        # 2. Instantiate Mock Bot and EssenceWallet Cog
        self.bot = MockBot(self.db)
        self.cog = EssenceWallet(self.bot)
        
        # 3. Create mock entities
        self.guild = MockGuild(id=9999)
        self.author = MockMember(id=1111, display_name="Sender")
        self.victim = MockMember(id=2222, display_name="Victim")
        self.protected_victim = MockMember(id=list(PROTECTED_USERS)[0], display_name="ProtectedUser")

        # Enable economy module by default for testing
        await database.set_module_enabled(self.db, self.guild.id, "economy", True)

    async def asyncTearDown(self):
        await self.db.close()

    # ── Bank Limit Tests ──────────────────────────────────────────────────────
    
    async def test_deposit_under_limit(self):
        # Wallet: 10,000, Bank: 0 -> Total: 10,000 -> 75% limit = 7,500
        user = await database.get_user(self.db, self.guild.id, self.author.id)
        user["balance"] = 10000
        user["bank_balance"] = 0
        await database.save_user(self.db, user)

        ctx = MockContext(self.author, self.guild, self.bot)
        await self.cog.deposit.callback(self.cog, ctx, "5k")

        # Assert deposit success
        updated_user = await database.get_user(self.db, self.guild.id, self.author.id)
        self.assertEqual(updated_user["balance"], 5000)
        self.assertEqual(updated_user["bank_balance"], 5000)
        self.assertEqual(len(ctx.sent_embeds), 1)
        self.assertIn("Deposited **5,000 Embers**", ctx.sent_embeds[0].description)

    async def test_deposit_exceeding_limit(self):
        # Wallet: 10,000, Bank: 0 -> Total: 10,000 -> 75% limit = 7,500
        user = await database.get_user(self.db, self.guild.id, self.author.id)
        user["balance"] = 10000
        user["bank_balance"] = 0
        await database.save_user(self.db, user)

        ctx = MockContext(self.author, self.guild, self.bot)
        await self.cog.deposit.callback(self.cog, ctx, "8k") # Should fail since 8,000 > 7,500

        # Assert no change to database
        updated_user = await database.get_user(self.db, self.guild.id, self.author.id)
        self.assertEqual(updated_user["balance"], 10000)
        self.assertEqual(updated_user["bank_balance"], 0)
        self.assertEqual(len(ctx.sent_messages), 1)
        self.assertIn("Your vault cannot exceed 75% of your total wealth", ctx.sent_messages[0])

    async def test_deposit_all(self):
        # Wallet: 10,000, Bank: 0 -> Total: 10,000 -> 75% limit = 7,500
        user = await database.get_user(self.db, self.guild.id, self.author.id)
        user["balance"] = 10000
        user["bank_balance"] = 0
        await database.save_user(self.db, user)

        ctx = MockContext(self.author, self.guild, self.bot)
        await self.cog.deposit.callback(self.cog, ctx, "all") # Should deposit exactly 7,500

        # Assert correct amount deposited
        updated_user = await database.get_user(self.db, self.guild.id, self.author.id)
        self.assertEqual(updated_user["balance"], 2500)
        self.assertEqual(updated_user["bank_balance"], 7500)
        self.assertEqual(len(ctx.sent_embeds), 1)
        self.assertIn("Deposited **7,500 Embers**", ctx.sent_embeds[0].description)

    async def test_deposit_all_already_at_limit(self):
        # Wallet: 2,500, Bank: 7,500 -> Total: 10,000 -> 75% limit = 7,500
        user = await database.get_user(self.db, self.guild.id, self.author.id)
        user["balance"] = 2500
        user["bank_balance"] = 7500
        await database.save_user(self.db, user)

        ctx = MockContext(self.author, self.guild, self.bot)
        await self.cog.deposit.callback(self.cog, ctx, "all") # Should fail gracefully

        # Assert no change
        updated_user = await database.get_user(self.db, self.guild.id, self.author.id)
        self.assertEqual(updated_user["balance"], 2500)
        self.assertEqual(updated_user["bank_balance"], 7500)
        self.assertEqual(len(ctx.sent_messages), 1)
        self.assertIn("Your vault has reached its limit", ctx.sent_messages[0])

    async def test_bank_command_shows_limit(self):
        user = await database.get_user(self.db, self.guild.id, self.author.id)
        user["balance"] = 4000
        user["bank_balance"] = 6000
        await database.save_user(self.db, user)

        ctx = MockContext(self.author, self.guild, self.bot)
        await self.cog.bank.callback(self.cog, ctx)

        # Assert the output displays total and vault limit
        self.assertEqual(len(ctx.sent_embeds), 1)
        embed = ctx.sent_embeds[0]
        self.assertIn("Vault:** 6,000 / 7,500 Embers", embed.description)
        self.assertIn("Total Wealth:** 10,000 Embers", embed.description)

    # ── Robbery Failure Transfer Tests ────────────────────────────────────────

    async def test_robbery_failure_protected_user(self):
        # Robber: 10,000, Protected Victim: 1,000
        robber_db = await database.get_user(self.db, self.guild.id, self.author.id)
        robber_db["balance"] = 10000
        await database.save_user(self.db, robber_db)

        victim_db = await database.get_user(self.db, self.guild.id, self.protected_victim.id)
        victim_db["balance"] = 1000
        await database.save_user(self.db, victim_db)

        # Cooldown must allow robbery
        await database.set_cooldown(self.db, self.guild.id, self.author.id, "rob", 0.0)

        ctx = MockContext(self.author, self.guild, self.bot)
        
        # Rob protected victim
        await self.cog.rob.callback(self.cog, ctx, self.protected_victim)

        # Assert robber lost penalty (5% of 10,000 = 500) and victim gained it
        robber_final = await database.get_user(self.db, self.guild.id, self.author.id)
        victim_final = await database.get_user(self.db, self.guild.id, self.protected_victim.id)

        self.assertEqual(robber_final["balance"], 9500)
        self.assertEqual(victim_final["balance"], 1500)
        self.assertEqual(len(ctx.sent_embeds), 1)
        self.assertIn("lost **500 Embers** as punishment, which were granted to **ProtectedUser**!", ctx.sent_embeds[0].description)

    @patch("random.random")
    async def test_robbery_failure_normal_user(self, mock_random):
        # Force a failure (ROB_SUCCESS_CHANCE = 0.45)
        mock_random.return_value = 0.99

        # Robber: 20,000, Victim: 1,000
        robber_db = await database.get_user(self.db, self.guild.id, self.author.id)
        robber_db["balance"] = 20000
        await database.save_user(self.db, robber_db)

        victim_db = await database.get_user(self.db, self.guild.id, self.victim.id)
        victim_db["balance"] = 1000
        await database.save_user(self.db, victim_db)

        # Cooldown must allow robbery
        await database.set_cooldown(self.db, self.guild.id, self.author.id, "rob", 0.0)

        ctx = MockContext(self.author, self.guild, self.bot)
        
        # Rob normal victim
        await self.cog.rob.callback(self.cog, ctx, self.victim)

        # Assert robber lost penalty (5% of 20,000 = 1000) and victim gained it
        robber_final = await database.get_user(self.db, self.guild.id, self.author.id)
        victim_final = await database.get_user(self.db, self.guild.id, self.victim.id)

        self.assertEqual(robber_final["balance"], 19000)
        self.assertEqual(victim_final["balance"], 2000)
        self.assertEqual(len(ctx.sent_embeds), 1)
        self.assertIn("lost **1,000 Embers** as punishment, which were granted to **Victim**!", ctx.sent_embeds[0].description)

if __name__ == "__main__":
    unittest.main()
