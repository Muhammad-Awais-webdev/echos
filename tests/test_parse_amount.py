"""Tests for the money-amount parsing helpers in cogs/economy_utils.py."""

import unittest

from cogs.economy_utils import MAX_WAGER, parse_amount, parse_wager, resolve_bet


class TestParseAmountValidInputs(unittest.TestCase):
    """parse_amount should return (int, None) for valid inputs."""

    # ── plain integers ──────────────────────────────────────────────────────
    def test_plain_integer(self):
        self.assertEqual(parse_amount("1000"), (1000, None))

    def test_plain_zero(self):
        self.assertEqual(parse_amount("0"), (0, None))

    # ── separators ─────────────────────────────────────────────────────────
    def test_underscore_separator(self):
        self.assertEqual(parse_amount("1_000_000"), (1_000_000, None))

    def test_comma_separator(self):
        self.assertEqual(parse_amount("1,500"), (1500, None))

    def test_comma_and_underscore_mixed(self):
        self.assertEqual(parse_amount("1,000_000"), (1_000_000, None))

    # ── k suffix ───────────────────────────────────────────────────────────
    def test_k_lowercase(self):
        self.assertEqual(parse_amount("1k"), (1_000, None))

    def test_k_uppercase(self):
        self.assertEqual(parse_amount("500K"), (500_000, None))

    def test_k_decimal(self):
        self.assertEqual(parse_amount("2.5k"), (2_500, None))

    # ── m suffix ───────────────────────────────────────────────────────────
    def test_m_lowercase(self):
        self.assertEqual(parse_amount("1m"), (1_000_000, None))

    def test_m_uppercase(self):
        self.assertEqual(parse_amount("1M"), (1_000_000, None))

    def test_m_decimal(self):
        self.assertEqual(parse_amount("2.5m"), (2_500_000, None))

    def test_m_small_decimal(self):
        self.assertEqual(parse_amount("0.5m"), (500_000, None))

    # ── b suffix ───────────────────────────────────────────────────────────
    def test_b_lowercase(self):
        self.assertEqual(parse_amount("1b"), (1_000_000_000, None))

    def test_b_uppercase(self):
        self.assertEqual(parse_amount("1B"), (1_000_000_000, None))

    def test_b_decimal(self):
        self.assertEqual(parse_amount("1.5b"), (1_500_000_000, None))

    # ── t suffix ───────────────────────────────────────────────────────────
    def test_t_lowercase(self):
        self.assertEqual(parse_amount("1t"), (1_000_000_000_000, None))

    def test_t_decimal(self):
        self.assertEqual(parse_amount("2.5t"), (2_500_000_000_000, None))

    # ── whitespace tolerance ────────────────────────────────────────────────
    def test_leading_trailing_whitespace(self):
        self.assertEqual(parse_amount("  1m  "), (1_000_000, None))

    # ── truncation (float → int) ────────────────────────────────────────────
    def test_decimal_truncation(self):
        # 1.9k = 1900.0 → 1900
        self.assertEqual(parse_amount("1.9k"), (1_900, None))


class TestParseAmountInvalidInputs(unittest.TestCase):
    """parse_amount should return (None, str) for invalid inputs."""

    def test_non_numeric_string(self):
        val, err = parse_amount("bad")
        self.assertIsNone(val)
        self.assertIsNotNone(err)

    def test_empty_string(self):
        val, err = parse_amount("")
        self.assertIsNone(val)
        self.assertIsNotNone(err)

    def test_only_suffix(self):
        # "m" with no number part → empty string before suffix
        val, err = parse_amount("m")
        self.assertIsNone(val)
        self.assertIsNotNone(err)

    def test_negative_number(self):
        val, err = parse_amount("-500")
        self.assertIsNone(val)
        self.assertIsNotNone(err)

    def test_negative_with_suffix(self):
        val, err = parse_amount("-1m")
        self.assertIsNone(val)
        self.assertIsNotNone(err)

    def test_unknown_suffix(self):
        val, err = parse_amount("5x")
        # 'x' is not a known suffix; falls through as a plain parse of "5x" → error
        self.assertIsNone(val)
        self.assertIsNotNone(err)

    def test_letters_in_number(self):
        val, err = parse_amount("1a2m")
        self.assertIsNone(val)
        self.assertIsNotNone(err)

    def test_double_dot(self):
        val, err = parse_amount("1.2.3m")
        self.assertIsNone(val)
        self.assertIsNotNone(err)

    def test_all_keyword_rejected(self):
        # "all" is not a number — resolve_bet handles it, parse_amount should not
        val, err = parse_amount("all")
        self.assertIsNone(val)
        self.assertIsNotNone(err)


class TestResolveBet(unittest.TestCase):
    """resolve_bet should handle the 'all' keyword and delegate numeric parsing."""

    def _user(self, balance: int) -> dict:
        return {"balance": balance}

    # ── "all" keyword ──────────────────────────────────────────────────────
    def test_all_returns_full_balance(self):
        self.assertEqual(resolve_bet(self._user(5000), "all"), (5000, None))

    def test_all_uppercase(self):
        self.assertEqual(resolve_bet(self._user(5000), "ALL"), (5000, None))

    def test_all_mixed_case(self):
        self.assertEqual(resolve_bet(self._user(5000), "All"), (5000, None))

    def test_all_with_zero_balance(self):
        val, err = resolve_bet(self._user(0), "all")
        self.assertEqual(val, 0)
        self.assertIsNotNone(err)

    def test_all_with_negative_balance(self):
        val, err = resolve_bet(self._user(-100), "all")
        self.assertEqual(val, 0)
        self.assertIsNotNone(err)

    # ── numeric delegation ─────────────────────────────────────────────────
    def test_plain_number(self):
        self.assertEqual(resolve_bet(self._user(1000), "500"), (500, None))

    def test_suffix_k(self):
        self.assertEqual(resolve_bet(self._user(10_000), "5k"), (5_000, None))

    def test_suffix_m(self):
        self.assertEqual(resolve_bet(self._user(5_000_000), "50k"), (MAX_WAGER, None))

    def test_over_cap_wager_is_rejected(self):
        amount, error = resolve_bet(self._user(5_000_000), "2m")
        self.assertEqual(amount, 0)
        self.assertIn("50,000", error)
        self.assertEqual(parse_wager("50001"), (0, error))

    def test_all_uses_at_most_the_wager_cap(self):
        self.assertEqual(resolve_bet(self._user(5_000_000), "all"), (MAX_WAGER, None))

    def test_invalid_returns_error(self):
        val, err = resolve_bet(self._user(1000), "abc")
        self.assertEqual(val, 0)
        self.assertIsNotNone(err)


if __name__ == "__main__":
    unittest.main()
