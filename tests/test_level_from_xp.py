"""Tests for level_from_xp in cogs/economy_utils.py.

These tests cover boundary values at level transitions, high levels, and edge
cases to ensure the O(1) closed-form implementation matches the expected
results from the original O(n) loop.
"""

import unittest

from cogs.economy_utils import level_from_xp, xp_for_level


class TestLevelFromXpEdgeCases(unittest.TestCase):
    """Edge cases: zero, negative, and one below first threshold."""

    def test_zero_xp(self):
        self.assertEqual(level_from_xp(0), 0)

    def test_negative_xp(self):
        # Callers should never pass negative XP, but the function must not crash.
        self.assertEqual(level_from_xp(-1), 0)

    def test_one_xp(self):
        # xp_for_level(1) = int(100 * 1**1.5) = 100; 1 < 100, so level 0.
        self.assertEqual(level_from_xp(1), 0)

    def test_just_below_level_1(self):
        threshold = xp_for_level(1)  # 100
        self.assertEqual(level_from_xp(threshold - 1), 0)

    def test_exactly_level_1(self):
        self.assertEqual(level_from_xp(xp_for_level(1)), 1)


class TestLevelFromXpBoundaries(unittest.TestCase):
    """Verify exact transition points for levels 1–20."""

    def _check_boundaries(self, level: int):
        threshold = xp_for_level(level)
        # Exactly at threshold → this level
        self.assertEqual(
            level_from_xp(threshold), level,
            f"xp={threshold} should be level {level}"
        )
        # One below → previous level
        self.assertEqual(
            level_from_xp(threshold - 1), level - 1,
            f"xp={threshold - 1} should be level {level - 1}"
        )

    def test_level_2_boundary(self):  self._check_boundaries(2)
    def test_level_3_boundary(self):  self._check_boundaries(3)
    def test_level_4_boundary(self):  self._check_boundaries(4)
    def test_level_5_boundary(self):  self._check_boundaries(5)
    def test_level_10_boundary(self): self._check_boundaries(10)
    def test_level_15_boundary(self): self._check_boundaries(15)
    def test_level_20_boundary(self): self._check_boundaries(20)


class TestLevelFromXpHighLevels(unittest.TestCase):
    """Ensure correctness holds at very high levels (stress the closed form)."""

    def _roundtrip(self, level: int):
        """xp_for_level(level) must map back to exactly 'level'."""
        xp = xp_for_level(level)
        self.assertEqual(
            level_from_xp(xp), level,
            f"Round-trip failed at level {level} (xp={xp})"
        )

    def test_level_50(self):   self._roundtrip(50)
    def test_level_100(self):  self._roundtrip(100)
    def test_level_200(self):  self._roundtrip(200)
    def test_level_500(self):  self._roundtrip(500)
    def test_level_1000(self): self._roundtrip(1000)


class TestLevelFromXpConsistency(unittest.TestCase):
    """Monotonicity: level must never decrease as XP increases."""

    def test_monotonic_over_range(self):
        prev = 0
        for xp in range(0, 100_001, 100):
            level = level_from_xp(xp)
            self.assertGreaterEqual(level, prev, f"Level went down at xp={xp}")
            prev = level


if __name__ == "__main__":
    unittest.main()
