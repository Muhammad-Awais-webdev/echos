"""Fresh, dictionary-backed letter clusters for the word games."""

from collections import Counter
import random

MIN_WORD_LENGTH = 4
MAX_WORD_LENGTH = 12
MIN_MATCHES = 60
CLUSTER_LENGTH = 3


def viable_clusters(dictionary: set[str]) -> tuple[str, ...]:
    """Build useful three-letter clusters from the loaded dictionary once."""
    counts = Counter()
    for raw_word in dictionary:
        word = raw_word.lower()
        if not word.isascii() or not word.isalpha() or not MIN_WORD_LENGTH <= len(word) <= MAX_WORD_LENGTH:
            continue
        counts.update({word[start:start + CLUSTER_LENGTH] for start in range(len(word) - CLUSTER_LENGTH + 1)})
    return tuple(cluster for cluster, matches in counts.items() if matches >= MIN_MATCHES)


class ClusterDeck:
    """Shuffle clusters per channel and avoid repeats until a deck is empty."""

    def __init__(self, dictionary: set[str]):
        self.clusters = viable_clusters(dictionary)
        self._decks: dict[int, list[str]] = {}
        self._last: dict[int, str] = {}

    def next(self, channel_id: int) -> str:
        deck = self._decks.get(channel_id)
        if not deck:
            deck = list(self.clusters)
            random.shuffle(deck)
            if len(deck) > 1 and deck[-1] == self._last.get(channel_id):
                deck[-1], deck[0] = deck[0], deck[-1]
            self._decks[channel_id] = deck
        cluster = deck.pop()
        self._last[channel_id] = cluster
        return cluster
