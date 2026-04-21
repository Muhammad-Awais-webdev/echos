import time
from discord.ext import commands

MODULE = "economy"

CURRENCY_NAME  = "Embers"
CURRENCY_EMOJI = "🔥"
DAILY_MIN, DAILY_MAX = 5000, 25000
WORK_MIN,  WORK_MAX  = 2000, 15000
WORK_COOLDOWN        = 3600
LEVEL_UP_BONUS       = 2000
XP_PER_MSG_MIN       = 10
XP_PER_MSG_MAX       = 25
XP_COOLDOWN          = 60
BOOST_MULTIPLIER     = 2
XP_MIN_LENGTH        = 10
ROB_COOLDOWN         = 3600
ROB_SUCCESS_CHANCE   = 0.45
ROB_STEAL_MIN        = 0.01
ROB_STEAL_MAX        = 0.05
ROB_FAIL_PENALTY     = 0.05

FD  = "<:FireDrop:1470746393160450052>"
RB  = "<a:RedButterflies:1470739935903354952>"
WB  = "<a:Whitebutterflies:1470742194984980480>"
WC  = "<a:WhiteCrystals:1470738643000889564>"
HS  = "<a:HangingStars:1470738099758956747>"
CD  = "<a:Candle:1470737591291740293>"
YS  = "<a:YellowSparkles:1470737619120947210>"
WS  = "<a:WhiteSparkles:1470737647084245106>"
DM  = "<a:diamond:1487072411898609796>"
FR  = "<a:Fire:1470748529612951704>"

PHASES = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]

WORK_LINES = [
    ("The silence yielded **{n} Embers**.",                "The echo will answer again in an hour."),
    ("Your quiet work gathered **{n} Embers**.",           "The echo remains."),
    ("From the dark, **{n} Embers** answered your presence.", "The echo remembers."),
    ("You brewed in silence — **{n} Embers** answered.",   "Echo listens."),
]

CARD_DECK = [2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 10, 10, 11] * 4

SLOT_REELS = [DM, FR, "♦", "📀", "💰", "⭐", "💣"]
SLOT_PAYOUTS = {
    (DM,  DM,  DM):  10,
    ("💰", "💰", "💰"):  8,
    ("♦",  "♦",  "♦"):  6,
    ("📀", "📀", "📀"):  5,
    (FR,  FR,  FR):   4,
    ("⭐", "⭐", "⭐"):  3,
    ("💣", "💣", "💣"):  2,
}
PAIR_MULTIPLIER = 0.5


def phase_label(level: int) -> str:
    if level == 0:
        return "Phase I"
    return f"Phase {PHASES[min(level - 1, len(PHASES) - 1)]}"


def xp_for_level(level: int) -> int:
    return int(100 * (level ** 1.5))


def level_from_xp(xp: int) -> int:
    """Return the level for a given XP total.

    Uses the closed-form inverse of ``xp_for_level(n) = int(100 * n**1.5)``
    (i.e. ``n = (xp / 100) ** (2/3)``) with a one-step guard to handle
    integer-rounding edge cases, giving O(1) performance instead of O(n).
    """
    if xp <= 0:
        return 0
    level = int((xp / 100) ** (2 / 3))
    # One-step correction in case rounding pushed us one too high
    while level > 0 and xp_for_level(level) > xp:
        level -= 1
    # One-step correction in case rounding left us one too low
    while xp_for_level(level + 1) <= xp:
        level += 1
    return level


def progress_bar(current, total, length=12) -> str:
    filled = int((current / max(total, 1)) * length)
    return "`" + "█" * filled + "░" * (length - filled) + "`"


# Suffix multipliers for shorthand amounts
_SUFFIXES = {
    "k": 1_000,
    "m": 1_000_000,
    "b": 1_000_000_000,
    "t": 1_000_000_000_000,
}


def parse_amount(raw: str) -> tuple[int | None, str | None]:
    """Parse a human-readable amount string into an integer.

    Supports:
    - Plain integers:           ``1000``
    - Underscore separators:   ``1_000_000``
    - Suffix shorthands:       ``1k``, ``2.5m``, ``1b``, ``3t``

    Returns ``(value, None)`` on success or ``(None, error_message)`` on failure.
    """
    cleaned = raw.strip().replace("_", "").replace(",", "")
    suffix  = cleaned[-1].lower() if cleaned and cleaned[-1].lower() in _SUFFIXES else None
    number  = cleaned[:-1] if suffix else cleaned
    try:
        value = float(number) if "." in number else int(number)
    except ValueError:
        return None, "✦ Amount must be a number (e.g. `5000`, `2.5m`, `1k`, `all`)."
    if suffix:
        value = value * _SUFFIXES[suffix]
    result = int(value)
    # Amount cannot be negative
    if result < 0:
        return None, "✦ Amount cannot be negative."
    return result, None


def resolve_bet(user: dict, raw: str) -> tuple[int, str | None]:
    if raw.lower() == "all":
        bal = user.get("balance", 0)
        if bal <= 0:
            return 0, "✦ You have no Embers to wager."
        return bal, None
    amt, err = parse_amount(raw)
    if err:
        return 0, err
    return amt, None


def hand_value(hand: list[int]) -> int:
    val  = sum(hand)
    aces = hand.count(11)
    while val > 21 and aces:
        val -= 10
        aces -= 1
    return val


def card_str(val: int) -> str:
    return "A" if val == 11 else str(val)


def owner_only():
    async def predicate(ctx):
        if ctx.author.id in ctx.bot.BOT_OWNERS:
            return True
        if ctx.guild and ctx.author.id == ctx.guild.owner_id:
            return True
        raise commands.CheckFailure("owner_only")
    return commands.check(predicate)


class EconomyData:
    def __init__(self, bot):
        self.bot = bot

    def _users_path(self, g):       return f"data/{g}/economy_users.json"
    def _shop_path(self, g):        return f"data/{g}/economy_shop.json"
    def _xp_roles_path(self, g):    return f"data/{g}/xp_roles.json"
    def _load_users(self, g):       return self.bot.load_json(self._users_path(g), {})
    def _save_users(self, g, d):    self.bot.save_json(self._users_path(g), d)
    def _load_shop(self, g):        return self.bot.load_json(self._shop_path(g), {"items": {}, "next_id": 1})
    def _save_shop(self, g, d):     self.bot.save_json(self._shop_path(g), d)
    def _load_xp_roles(self, g):    return self.bot.load_json(self._xp_roles_path(g), [])
    def _save_xp_roles(self, g, d): self.bot.save_json(self._xp_roles_path(g), d)

    def _get_user(self, guild_id, user_id) -> dict:
        data = self._load_users(guild_id)
        uid  = str(user_id)
        if uid not in data:
            # New user — create with all required fields in one shot (single save).
            data[uid] = {
                "xp": 0, "balance": 0, "bank_balance": 0,
                "inventory": [], "daily_last": 0, "work_last": 0, "messages": 0
            }
            self._save_users(guild_id, data)
        else:
            # Migrate pre-existing records that pre-date the bank_balance field.
            user = data[uid]
            if "bank_balance" not in user:
                user["bank_balance"] = 0
                self._save_users(guild_id, data)
        return data[uid]

    def _save_user(self, guild_id, user_id, user_data):
        data = self._load_users(guild_id)
        data[str(user_id)] = user_data
        self._save_users(guild_id, data)

    def _is_boosted(self, user: dict) -> bool:
        return time.time() < user.get("boost_until", 0)
