import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

import aiosqlite
import discord

import db
from cogs.announcements import ANNOUNCEMENT, ReleaseAnnouncements


class ReleaseAnnouncementTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.conn = await aiosqlite.connect(":memory:")
        self.addAsyncCleanup(self.conn.close)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.executescript(db._SCHEMA)
        self.cog = ReleaseAnnouncements()

    def context(self, guild_id, channel_id=20):
        return SimpleNamespace(
            guild=None if guild_id is None else SimpleNamespace(id=guild_id),
            channel=SimpleNamespace(id=channel_id, send=AsyncMock()),
            bot=SimpleNamespace(db=self.conn),
            author=SimpleNamespace(bot=False),
        )

    async def test_concurrent_commands_and_new_cog_send_only_once_per_server(self):
        first = self.context(1)
        second = self.context(2)
        await asyncio.gather(*(self.cog.on_command_completion(first) for _ in range(10)))
        await ReleaseAnnouncements().on_command_completion(first)
        await self.cog.on_command_completion(second)
        first.channel.send.assert_awaited_once()
        second.channel.send.assert_awaited_once()
        payload = first.channel.send.await_args
        self.assertEqual(payload.args, (ANNOUNCEMENT,))
        self.assertEqual(payload.kwargs["allowed_mentions"].to_dict(), {"parse": []})
        self.assertLessEqual(len(ANNOUNCEMENT), 2000)

    async def test_disallowed_channel_or_dm_does_not_consume_announcement(self):
        await db.add_allowed_channel(self.conn, 1, 21)
        dm, disallowed, allowed = self.context(None), self.context(1), self.context(1, 21)
        for ctx in (dm, disallowed, allowed):
            await self.cog.on_command_completion(ctx)
        dm.channel.send.assert_not_called()
        disallowed.channel.send.assert_not_called()
        allowed.channel.send.assert_awaited_once()

    async def test_rejected_send_can_retry_but_ambiguous_error_cannot(self):
        ctx = self.context(1)
        denied = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Denied")
        ctx.channel.send.side_effect = denied
        await self.cog.on_command_completion(ctx)
        ctx.channel.send.side_effect = TimeoutError()
        with self.assertLogs("cogs.announcements", "ERROR"):
            await self.cog.on_command_completion(ctx)
        ctx.channel.send.side_effect = None
        await self.cog.on_command_completion(ctx)
        self.assertEqual(ctx.channel.send.await_count, 2)
