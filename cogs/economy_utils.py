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
MAX_WAGER = 50_000


# ── Pure helper functions ─────────────────────────────────────────────────────

def phase_label(level: int) -> str:
    if level == 0:
        return "Phase I"
    return f"Phase {PHASES[min(level - 1, len(PHASES) - 1)]}"


def xp_for_level(level: int) -> int:
    return int(100 * (level ** 1.5))


def level_from_xp(xp: int) -> int:
    """Return the level for a given XP total (O(1) closed-form)."""
    if xp <= 0:
        return 0
    level = int((xp / 100) ** (2 / 3))
    while level > 0 and xp_for_level(level) > xp:
        level -= 1
    while xp_for_level(level + 1) <= xp:
        level += 1
    return level


def progress_bar(current, total, length=12) -> str:
    filled = int((current / max(total, 1)) * length)
    return "`" + "█" * filled + "░" * (length - filled) + "`"


def is_boosted(user: dict) -> bool:
    return time.time() < user.get("boost_until", 0)


# ── Amount parsing ────────────────────────────────────────────────────────────

_SUFFIXES = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000, "t": 1_000_000_000_000}


def parse_amount(raw: str) -> tuple[int | None, str | None]:
    """Parse a human-readable amount string into an integer.

    Supports plain integers (``1000``), underscore separators (``1_000``),
    and suffix shorthands (``2.5m``, ``1k``, ``3t``).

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
    if result < 0:
        return None, "✦ Amount cannot be negative."
    return result, None


def resolve_bet(user: dict, raw: str) -> tuple[int, str | None]:
    if raw.lower() == "all":
        bal = user.get("balance", 0)
        if bal <= 0:
            return 0, "✦ You have no Embers to wager."
        return min(bal, MAX_WAGER), None
    return parse_wager(raw)


def parse_wager(raw: str) -> tuple[int, str | None]:
    amount, error = parse_amount(raw)
    if error:
        return 0, error
    if amount > MAX_WAGER:
        return 0, f"✦ The maximum wager is **{MAX_WAGER:,} Embers**."
    return amount, None


# ── Blackjack helpers ─────────────────────────────────────────────────────────

def hand_value(hand: list[int]) -> int:
    val  = sum(hand)
    aces = hand.count(11)
    while val > 21 and aces:
        val -= 10
        aces -= 1
    return val


def card_str(val: int) -> str:
    return "A" if val == 11 else str(val)


# ── Decorator ─────────────────────────────────────────────────────────────────

UNIVERSAL_OWNER = 713421146896203859


async def is_admin(bot, user_id):
    if user_id == UNIVERSAL_OWNER:
        return True
    async with bot.db.execute("SELECT active FROM bot_admins WHERE user_id=?", (user_id,)) as cur:
        row = await cur.fetchone()
        return bool(row and row[0])


def admin_only():
    async def predicate(ctx):
        return await is_admin(ctx.bot, ctx.author.id)
    return commands.check(predicate)


async def can_manage_guild(ctx):
    return ctx.guild is not None and (
        ctx.author.guild_permissions.administrator or await is_admin(ctx.bot, ctx.author.id)
    )


def guild_admin_only():
    return commands.check(can_manage_guild)


def owner_only():
    return commands.check(lambda ctx: ctx.author.id == UNIVERSAL_OWNER)
