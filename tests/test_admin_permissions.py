import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import aiosqlite
import discord
from discord.ext import commands

import db
from bot import bot
from cogs.admin import Admin, PanelView
from cogs.economy_shop import ReliquaryShop
from cogs.economy_utils import UNIVERSAL_OWNER
from enums import GranteeType, Permission


class AdminPermissionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.conn = await aiosqlite.connect(":memory:")
        self.addAsyncCleanup(self.conn.close)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.executescript(db._SCHEMA)
        await db.add_allowed_channel(self.conn, 1, 30)
        await self.conn.execute("INSERT INTO bot_admins VALUES (11, 1)")
        self.enterContext(patch.object(bot, "db", self.conn, create=True))
        self.ctx = SimpleNamespace(
            bot=bot, command=None, guild=SimpleNamespace(id=1), channel=SimpleNamespace(id=20),
            author=SimpleNamespace(id=10, roles=[], guild_permissions=discord.Permissions(administrator=True)),
        )

    async def test_server_admin_can_manage_settings_from_unlisted_channel(self):
        for command in (Admin.attuned, Admin.channels, Admin.bindrole, Admin.conduit):
            self.assertTrue(await command.can_run(self.ctx))
        for command in (Admin.addadmin, Admin.run_sql, ReliquaryShop.relic_add, ReliquaryShop.relics):
            with self.assertRaises(commands.CheckFailure):
                await command.can_run(self.ctx)
        await db.grant_permission(self.conn, 1, Permission.USE_BOT, GranteeType.USER, 10)
        self.ctx.channel.id = 30
        self.assertTrue(await ReliquaryShop.relics.can_run(self.ctx))
        self.assertFalse(await ReliquaryShop.relic_add.can_run(self.ctx))
        self.ctx.guild = None
        with self.assertRaises(commands.CheckFailure):
            await Admin.attuned.can_run(self.ctx)

    async def test_echo_admins_keep_access_and_ordinary_members_are_denied(self):
        self.ctx.author.guild_permissions = discord.Permissions.none()
        with self.assertRaises(commands.CheckFailure):
            await Admin.attuned.can_run(self.ctx)
        self.ctx.author.id = 11
        self.assertTrue(await Admin.attuned.can_run(self.ctx))
        self.assertTrue(await ReliquaryShop.relic_add.can_run(self.ctx))
        self.assertFalse(await Admin.run_sql.can_run(self.ctx))
        self.ctx.author.id = UNIVERSAL_OWNER
        self.assertTrue(await Admin.run_sql.can_run(self.ctx))

    async def test_control_panel_rechecks_server_admin_permissions(self):
        panel = PanelView(bot, 1, {})
        callback = panel.children[0].callback
        interaction = SimpleNamespace(user=self.ctx.author, response=AsyncMock())
        await callback(interaction)
        interaction.response.edit_message.assert_awaited_once()
        self.assertFalse(await db.is_module_enabled(self.conn, 1, "highlights"))
        interaction.user.guild_permissions = discord.Permissions.none()
        await callback(interaction)
        interaction.response.send_message.assert_awaited_once()
        self.assertFalse(await db.is_module_enabled(self.conn, 1, "highlights"))
