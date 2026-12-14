import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from cogs.arcade import LongestRound, countdown_bar
from cogs.word_clusters import ClusterDeck, viable_clusters


class WordGamesTests(unittest.IsolatedAsyncioTestCase):
    async def test_longest_chat_accepts_multiple_messages_and_cleans_up(self):
        listeners = {}
        message = SimpleNamespace(edit=AsyncMock())
        bot = SimpleNamespace(
            add_listener=lambda listener, name: listeners.update({name: listener}),
            remove_listener=lambda listener, name: listeners.pop(name),
            can_run=AsyncMock(return_value=True),
        )
        ctx = SimpleNamespace(bot=bot, channel=SimpleNamespace(id=3), send=AsyncMock(return_value=message))
        game = LongestRound(ctx, {"string", "stringent"}, "str")
        game.duration = 0.05
        play = asyncio.create_task(game.play())
        await asyncio.sleep(0)
        player = SimpleNamespace(id=5, bot=False)
        first = SimpleNamespace(content="string", channel=ctx.channel, author=player, add_reaction=AsyncMock())
        second = SimpleNamespace(content="  STRINGENT  ", channel=ctx.channel, author=player, add_reaction=AsyncMock())
        outsider = SimpleNamespace(content="stringent", channel=SimpleNamespace(id=4),
                                   author=player, add_reaction=AsyncMock())
        for reply in (first, second, outsider):
            await listeners["on_message"](reply)
        await play
        self.assertEqual(game.answers, {5: "stringent"})
        self.assertEqual(first.add_reaction.await_count, 1)
        self.assertEqual(second.add_reaction.await_count, 1)
        outsider.add_reaction.assert_not_awaited()
        self.assertEqual(listeners, {})

    async def test_countdown_bar_shrinks_to_zero(self):
        self.assertEqual(countdown_bar(15, 15).count("█"), 20)
        self.assertEqual(countdown_bar(7, 15).count("█"), 9)
        self.assertEqual(countdown_bar(-1, 15), "`" + "░" * 20 + "` **0s**")

    async def test_cluster_deck_uses_distinct_answers_and_shuffles_without_repeats(self):
        self.assertNotIn("aaa", viable_clusters({"aaaaaa"}))
        deck = ClusterDeck(set())
        deck.clusters = ("str", "ing", "art")
        draws = [deck.next(3) for _ in range(6)]
        self.assertEqual(set(draws[:3]), set(deck.clusters))
        self.assertEqual(set(draws[3:]), set(deck.clusters))
        self.assertNotEqual(draws[2], draws[3])
