"""
db.py — async SQLite data layer.

One shared connection (data/echos.db) opened at bot startup via `init_db(bot)`.
All helpers are async and use the connection stored on `bot.db`.

Tables
------
  economy_users     — user stats: xp, balance, bank_balance, messages, boost_until
  cooldowns         — per-user per-action timestamps (daily, work, rob, …)
  inventory         — items owned by a user; links to shop_items where possible
  shop_items        — reliquary/shop catalogue per guild
  xp_roles          — roles allowed to earn XP per guild
  modules           — module enabled/disabled state per guild
  permissions       — named permissions defined per guild
  permission_grants — who (user or role) holds each permission
"""

import aiosqlite
import os

from enums import Cooldown, ItemType, GranteeType, Permission

DB_PATH = "data/echos.db"

# ── Schema ────────────────────────────────────────────────────────────────────

_SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS bot_admins (
    user_id INTEGER PRIMARY KEY,
    active INTEGER NOT NULL DEFAULT 1
);
INSERT OR IGNORE INTO bot_admins(user_id) VALUES
    (615675092810334249), (952049826089037894),
    (680811905815674931), (324442386816172035);

-- Core user stats: permanent progression + current balances + active boost.
-- Cooldowns live in their own table so new actions never need a schema change.
CREATE TABLE IF NOT EXISTS economy_users (
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    xp           INTEGER NOT NULL DEFAULT 0,
    balance      INTEGER NOT NULL DEFAULT 0,
    bank_balance INTEGER NOT NULL DEFAULT 0,
    messages     INTEGER NOT NULL DEFAULT 0,
    boost_until  REAL    NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);

-- Built-in reliquary stock, remaining charm charges and hatched familiars.
CREATE TABLE IF NOT EXISTS familiar_inventory (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    item TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK(quantity >= 0),
    equipped INTEGER NOT NULL DEFAULT 0 CHECK(equipped IN (0, 1)),
    PRIMARY KEY (guild_id, user_id, item)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_familiar_equipped
ON familiar_inventory(guild_id, user_id) WHERE equipped = 1;

-- Per-user, per-action cooldown timestamps.
-- 'action' is a free-form key: 'daily', 'work', 'rob', etc.
-- Adding a new cooldown requires no schema change — just use a new action name.
CREATE TABLE IF NOT EXISTS cooldowns (
    guild_id  INTEGER NOT NULL,
    user_id   INTEGER NOT NULL,
    action    TEXT    NOT NULL,
    last_used REAL    NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, action)
);

CREATE TABLE IF NOT EXISTS cooldown_exemptions (
    guild_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    scope TEXT NOT NULL CHECK(scope IN ('channel', 'player', 'server')),
    target_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, action, scope, target_id)
);

-- Items owned by users. shop_item_id links to the original catalogue entry
-- (nullable: SET NULL when a shop item is deleted, preserving the history row).
CREATE TABLE IF NOT EXISTS inventory (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    shop_item_id INTEGER REFERENCES shop_items(id) ON DELETE SET NULL,
    name         TEXT    NOT NULL  -- snapshot of item name at time of purchase
);

-- Shop catalogue. type is constrained; type-specific columns are nullable.
CREATE TABLE IF NOT EXISTS shop_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    name        TEXT    NOT NULL,
    price       INTEGER NOT NULL CHECK (price > 0),
    type        TEXT    NOT NULL DEFAULT 'item'
                    CHECK (type IN ('item', 'role', 'boost')),
    role_id     INTEGER,                                -- type='role' only
    boost_hours INTEGER CHECK (boost_hours IS NULL OR boost_hours > 0)  -- type='boost' only
);

CREATE TABLE IF NOT EXISTS xp_roles (
    guild_id INTEGER NOT NULL,
    role_id  INTEGER NOT NULL,
    PRIMARY KEY (guild_id, role_id)
);

CREATE TABLE IF NOT EXISTS modules (
    guild_id INTEGER NOT NULL,
    module   TEXT    NOT NULL,
    enabled  INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    PRIMARY KEY (guild_id, module)
);

-- Named permissions scoped to a guild.
CREATE TABLE IF NOT EXISTS permissions (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    name     TEXT    NOT NULL,
    UNIQUE (guild_id, name)
);

-- Who holds each permission: a Discord user or a Discord role.
CREATE TABLE IF NOT EXISTS permission_grants (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    permission_id INTEGER NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    grantee_type  TEXT    NOT NULL CHECK (grantee_type IN ('user', 'role')),
    grantee_id    INTEGER NOT NULL,
    UNIQUE (permission_id, grantee_type, grantee_id)
);

-- Bounties placed on users.
CREATE TABLE IF NOT EXISTS bounties (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    target_id  INTEGER NOT NULL,
    placer_id  INTEGER NOT NULL,
    amount     INTEGER NOT NULL CHECK (amount > 0)
);

-- Highlights set by users
CREATE TABLE IF NOT EXISTS highlights (
    guild_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    word     TEXT    NOT NULL,
    PRIMARY KEY (guild_id, user_id, word)
);

-- ── Indexes ────────────────────────────────────────────────────────────────
-- Leaderboard queries sort the full guild set; these make them fast.
CREATE INDEX IF NOT EXISTS idx_users_xp      ON economy_users (guild_id, xp DESC);
CREATE INDEX IF NOT EXISTS idx_users_balance  ON economy_users (guild_id, balance DESC);
-- Inventory and cooldown lookups are always by (guild_id, user_id).
CREATE INDEX IF NOT EXISTS idx_inventory_user ON inventory  (guild_id, user_id);
CREATE INDEX IF NOT EXISTS idx_cooldowns_user ON cooldowns  (guild_id, user_id);
-- Shop is always queried by guild.
CREATE INDEX IF NOT EXISTS idx_shop_guild     ON shop_items (guild_id);
-- Bounties are queried by target
CREATE INDEX IF NOT EXISTS idx_bounties_target ON bounties (guild_id, target_id);
-- highlights are queried by user
CREATE INDEX IF NOT EXISTS idx_highlights_guild ON highlights (guild_id);

-- Channel whitelist: if rows exist for a guild, only those channels can use the bot.
-- Empty = all channels allowed.
CREATE TABLE IF NOT EXISTS heist_rewards (
    event_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    awarded_at INTEGER NOT NULL,
    PRIMARY KEY (event_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_heist_rewards ON heist_rewards(guild_id, user_id, awarded_at);

CREATE TABLE IF NOT EXISTS channel_filters (
    guild_id   INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, channel_id)
);
"""


# ── Connection init ───────────────────────────────────────────────────────────

async def init_db(bot):
    """Open the shared DB connection, apply schema, attach to bot."""
    os.makedirs("data", exist_ok=True)
    conn = await aiosqlite.connect(DB_PATH)
    conn.row_factory = aiosqlite.Row
    await conn.executescript(_SCHEMA)
    await conn.commit()
    bot.db = conn


# ── Economy users ─────────────────────────────────────────────────────────────

async def get_user(db, guild_id: int, user_id: int) -> dict:
    """Return user row as a plain dict, inserting defaults if the user is new."""
    async with db.execute(
        "SELECT * FROM economy_users WHERE guild_id=? AND user_id=?",
        (guild_id, user_id),
    ) as cur:
        row = await cur.fetchone()

    if row is None:
        await db.execute(
            "INSERT OR IGNORE INTO economy_users (guild_id, user_id) VALUES (?, ?)",
            (guild_id, user_id),
        )
        await db.commit()
        async with db.execute("SELECT * FROM economy_users WHERE guild_id=? AND user_id=?", (guild_id, user_id)) as cur:
            row = await cur.fetchone()
    return {**dict(row), "_loaded_balance": row["balance"]}


async def save_user(db, user: dict):
    """Apply wallet deltas so an overlapping reward or shop purchase survives this save."""
    params = {**user, "balance_delta": None}
    if "_loaded_balance" in user:
        params["balance_delta"] = user["balance"] - user["_loaded_balance"]
    async with db.execute(
        """
        INSERT INTO economy_users
            (guild_id, user_id, xp, balance, bank_balance, messages, boost_until)
        VALUES (:guild_id, :user_id, :xp, :balance, :bank_balance, :messages, :boost_until)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
            xp           = excluded.xp,
            balance      = COALESCE(economy_users.balance + :balance_delta, excluded.balance),
            bank_balance = excluded.bank_balance,
            messages     = excluded.messages,
            boost_until  = excluded.boost_until
        WHERE :balance_delta IS NULL OR economy_users.balance + :balance_delta >= 0
        RETURNING balance
        """,
        params,
    ) as cursor:
        row = await cursor.fetchone()
    await db.commit()
    if row is None:
        raise ValueError("Your available balance changed before the transaction completed.")
    user["balance"] = user["_loaded_balance"] = row[0]


async def get_all_users(db, guild_id: int) -> list[dict]:
    """All users for a guild, sorted by XP descending (uses idx_users_xp)."""
    async with db.execute(
        "SELECT * FROM economy_users WHERE guild_id=? ORDER BY xp DESC",
        (guild_id,),
    ) as cur:
        return [dict(r) for r in await cur.fetchall()]


# ── Bounties ──────────────────────────────────────────────────────────────────

async def get_bounties(db, guild_id: int, target_id: int) -> list[dict]:
    """Return all active bounties for a user."""
    async with db.execute(
        "SELECT * FROM bounties WHERE guild_id=? AND target_id=?",
        (guild_id, target_id),
    ) as cur:
        return [dict(r) for r in await cur.fetchall()]


async def add_bounty(db, guild_id: int, target_id: int, placer_id: int, amount: int):
    """Add a bounty on a user."""
    await db.execute(
        "INSERT INTO bounties (guild_id, target_id, placer_id, amount) VALUES (?, ?, ?, ?)",
        (guild_id, target_id, placer_id, amount),
    )
    await db.commit()


async def clear_bounties(db, guild_id: int, target_id: int):
    """Clear all bounties for a user (e.g. after they are successfully robbed)."""
    await db.execute(
        "DELETE FROM bounties WHERE guild_id=? AND target_id=?",
        (guild_id, target_id),
    )
    await db.commit()


# ── Cooldowns ─────────────────────────────────────────────────────────────────

async def cooldown_exempt(conn, guild_id, action, user_id, channel_id):
    async with conn.execute("""
        SELECT 1 FROM cooldown_exemptions
        WHERE guild_id=? AND action=? AND (
            scope='server' OR (scope='player' AND target_id=?) OR (scope='channel' AND target_id=?)
        ) LIMIT 1
    """, (guild_id, action, user_id, channel_id)) as cursor:
        return await cursor.fetchone() is not None


async def start_cooldown(conn, guild_id, user_id, action, now, seconds):
    async with conn.execute("""
        INSERT INTO cooldowns(guild_id,user_id,action,last_used) VALUES (?,?,?,?)
        ON CONFLICT(guild_id,user_id,action) DO UPDATE SET last_used=excluded.last_used
        WHERE cooldowns.last_used <= excluded.last_used - ?
        RETURNING last_used
    """, (guild_id, user_id, action, now, seconds)) as cursor:
        started = await cursor.fetchone()
    await conn.commit()
    if started:
        return 0
    return max(0, await get_cooldown(conn, guild_id, user_id, action) + seconds - now)


async def get_cooldown(db, guild_id: int, user_id: int, action: Cooldown) -> float:
    """Return the last_used timestamp for an action, or 0.0 if never used."""
    async with db.execute(
        "SELECT last_used FROM cooldowns WHERE guild_id=? AND user_id=? AND action=?",
        (guild_id, user_id, action),
    ) as cur:
        row = await cur.fetchone()
    return row["last_used"] if row else 0.0


async def set_cooldown(db, guild_id: int, user_id: int, action: Cooldown, timestamp: float):
    """Upsert the last_used timestamp for an action."""
    await db.execute(
        """
        INSERT INTO cooldowns (guild_id, user_id, action, last_used)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(guild_id, user_id, action) DO UPDATE SET last_used = excluded.last_used
        """,
        (guild_id, user_id, action, timestamp),
    )
    await db.commit()


# ── Inventory ─────────────────────────────────────────────────────────────────

async def get_inventory(db, guild_id: int, user_id: int) -> list[str]:
    """Return item names owned by a user (uses idx_inventory_user)."""
    async with db.execute(
        "SELECT name FROM inventory WHERE guild_id=? AND user_id=?",
        (guild_id, user_id),
    ) as cur:
        return [r["name"] for r in await cur.fetchall()]


async def add_inventory_item(db, guild_id: int, user_id: int, name: str,
                             shop_item_id: int | None = None):
    """Add an item to a user's inventory, optionally linking to the shop row."""
    await db.execute(
        "INSERT INTO inventory (guild_id, user_id, shop_item_id, name) VALUES (?, ?, ?, ?)",
        (guild_id, user_id, shop_item_id, name),
    )
    await db.commit()


# ── Shop ──────────────────────────────────────────────────────────────────────

async def get_shop_items(db, guild_id: int) -> list[dict]:
    async with db.execute(
        "SELECT * FROM shop_items WHERE guild_id=? ORDER BY id",
        (guild_id,),
    ) as cur:
        return [dict(r) for r in await cur.fetchall()]


async def get_shop_item(db, guild_id: int, item_id: int) -> dict | None:
    async with db.execute(
        "SELECT * FROM shop_items WHERE guild_id=? AND id=?",
        (guild_id, item_id),
    ) as cur:
        row = await cur.fetchone()
        return dict(row) if row else None


async def add_shop_item(db, guild_id: int, name: str, price: int,
                        type_: ItemType = ItemType.ITEM, role_id: int = None,
                        boost_hours: int = None) -> int:
    cur = await db.execute(
        "INSERT INTO shop_items (guild_id, name, price, type, role_id, boost_hours) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (guild_id, name, price, type_, role_id, boost_hours),
    )
    await db.commit()
    return cur.lastrowid


async def remove_shop_item(db, guild_id: int, item_id: int) -> bool:
    cur = await db.execute(
        "DELETE FROM shop_items WHERE guild_id=? AND id=?",
        (guild_id, item_id),
    )
    await db.commit()
    return cur.rowcount > 0


# ── XP roles ─────────────────────────────────────────────────────────────────

async def get_xp_roles(db, guild_id: int) -> list[int]:
    async with db.execute(
        "SELECT role_id FROM xp_roles WHERE guild_id=?", (guild_id,)
    ) as cur:
        return [r["role_id"] for r in await cur.fetchall()]


async def add_xp_role(db, guild_id: int, role_id: int):
    await db.execute(
        "INSERT OR IGNORE INTO xp_roles (guild_id, role_id) VALUES (?, ?)",
        (guild_id, role_id),
    )
    await db.commit()


async def remove_xp_role(db, guild_id: int, role_id: int) -> bool:
    cur = await db.execute(
        "DELETE FROM xp_roles WHERE guild_id=? AND role_id=?",
        (guild_id, role_id),
    )
    await db.commit()
    return cur.rowcount > 0


async def clear_xp_roles(db, guild_id: int):
    await db.execute("DELETE FROM xp_roles WHERE guild_id=?", (guild_id,))
    await db.commit()


# ── Modules ───────────────────────────────────────────────────────────────────

async def is_module_enabled(db, guild_id: int, module: str) -> bool:
    async with db.execute(
        "SELECT enabled FROM modules WHERE guild_id=? AND module=?",
        (guild_id, module),
    ) as cur:
        row = await cur.fetchone()
    return bool(row["enabled"]) if row else True  # default: enabled


async def set_module_enabled(db, guild_id: int, module: str, enabled: bool):
    await db.execute(
        """
        INSERT INTO modules (guild_id, module, enabled) VALUES (?, ?, ?)
        ON CONFLICT(guild_id, module) DO UPDATE SET enabled = excluded.enabled
        """,
        (guild_id, module, int(enabled)),
    )
    await db.commit()


async def get_all_modules(db, guild_id: int) -> dict[str, bool]:
    async with db.execute(
        "SELECT module, enabled FROM modules WHERE guild_id=?", (guild_id,)
    ) as cur:
        return {r["module"]: bool(r["enabled"]) for r in await cur.fetchall()}


# ── Permissions ───────────────────────────────────────────────────────────────

async def _ensure_permission(db, guild_id: int, name: str) -> int:
    """Return the permission id, creating the row if it doesn't exist."""
    await db.execute(
        "INSERT OR IGNORE INTO permissions (guild_id, name) VALUES (?, ?)",
        (guild_id, name),
    )
    await db.commit()
    async with db.execute(
        "SELECT id FROM permissions WHERE guild_id=? AND name=?",
        (guild_id, name),
    ) as cur:
        return (await cur.fetchone())["id"]


async def grant_permission(db, guild_id: int, name: Permission,
                           grantee_type: GranteeType, grantee_id: int):
    perm_id = await _ensure_permission(db, guild_id, name)
    await db.execute(
        "INSERT OR IGNORE INTO permission_grants "
        "(permission_id, grantee_type, grantee_id) VALUES (?, ?, ?)",
        (perm_id, grantee_type, grantee_id),
    )
    await db.commit()


async def revoke_permission(db, guild_id: int, name: Permission,
                            grantee_type: GranteeType, grantee_id: int) -> bool:
    async with db.execute(
        "SELECT id FROM permissions WHERE guild_id=? AND name=?",
        (guild_id, name),
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return False
    cur = await db.execute(
        "DELETE FROM permission_grants "
        "WHERE permission_id=? AND grantee_type=? AND grantee_id=?",
        (row["id"], grantee_type, grantee_id),
    )
    await db.commit()
    return cur.rowcount > 0


async def has_permission(db, guild_id: int, name: Permission,
                         user_id: int, role_ids: list[int]) -> bool:
    """
    True if the user or any of their roles holds the named permission.
    True (open access) if the permission row doesn't exist for this guild.
    """
    async with db.execute(
        "SELECT id FROM permissions WHERE guild_id=? AND name=?",
        (guild_id, name),
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return True  # undefined → open to all

    perm_id = row["id"]

    async with db.execute(
        "SELECT 1 FROM permission_grants "
        "WHERE permission_id=? AND grantee_type='user' AND grantee_id=?",
        (perm_id, user_id),
    ) as cur:
        if await cur.fetchone():
            return True

    if role_ids:
        placeholders = ",".join("?" * len(role_ids))
        async with db.execute(
            f"SELECT 1 FROM permission_grants "
            f"WHERE permission_id=? AND grantee_type='role' "
            f"AND grantee_id IN ({placeholders})",
            (perm_id, *role_ids),
        ) as cur:
            if await cur.fetchone():
                return True

    return False


async def get_permission_grants(db, guild_id: int, name: Permission) -> dict:
    """Return {'users': [...], 'roles': [...]} of grantee IDs."""
    async with db.execute(
        "SELECT id FROM permissions WHERE guild_id=? AND name=?",
        (guild_id, name),
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return {"users": [], "roles": []}

    async with db.execute(
        "SELECT grantee_type, grantee_id FROM permission_grants WHERE permission_id=?",
        (row["id"],),
    ) as cur:
        rows = await cur.fetchall()

    return {
        "users": [r["grantee_id"] for r in rows if r["grantee_type"] == "user"],
        "roles": [r["grantee_id"] for r in rows if r["grantee_type"] == "role"],
    }


async def get_highlights(db, guild_id: int, user_id: int) -> list[str]:
    async with db.execute(
        "SELECT word FROM highlights WHERE guild_id=? AND user_id=?",
        (guild_id, user_id),
    ) as cur:
        rows = await cur.fetchall()
    return [r["word"] for r in rows]

async def get_all_highlights(db, guild_id: int) -> dict[int, list[str]]:
    async with db.execute(
        "SELECT user_id, word FROM highlights WHERE guild_id=?",
        (guild_id,),
    ) as cur:
        rows = await cur.fetchall()
    result: dict[int, list[str]] = {}
    for r in rows:
        result.setdefault(r["user_id"], []).append(r["word"])
    return result

async def add_highlight(db, guild_id: int, user_id: int, word: str) -> bool:
    async with db.execute(
        "SELECT 1 FROM highlights WHERE guild_id=? AND user_id=? AND word=?",
        (guild_id, user_id, word),
    ) as cur:
        exists = await cur.fetchone()
    if exists:
        return False
    await db.execute(
        "INSERT INTO highlights (guild_id, user_id, word) VALUES (?, ?, ?)",
        (guild_id, user_id, word),
    )
    await db.commit()
    return True

async def remove_highlight(db, guild_id: int, user_id: int, word: str) -> bool:
    async with db.execute(
        "SELECT 1 FROM highlights WHERE guild_id=? AND user_id=? AND word=?",
        (guild_id, user_id, word),
    ) as cur:
        exists = await cur.fetchone()
    if not exists:
        return False
    await db.execute(
        "DELETE FROM highlights WHERE guild_id=? AND user_id=? AND word=?",
        (guild_id, user_id, word),
    )
    await db.commit()
    return True

async def clear_highlights(db, guild_id: int, user_id: int):
    await db.execute(
        "DELETE FROM highlights WHERE guild_id=? AND user_id=?",
        (guild_id, user_id),
    )
    await db.commit()

async def count_highlights(db, guild_id: int, user_id: int) -> int:
    async with db.execute(
        "SELECT COUNT(*) FROM highlights WHERE guild_id=? AND user_id=?",
        (guild_id, user_id),
    ) as cur:
        row = await cur.fetchone()
    return row[0]


# ── Channel filters ───────────────────────────────────────────────────────────

async def get_allowed_channels(db, guild_id: int) -> list[int]:
    async with db.execute(
        "SELECT channel_id FROM channel_filters WHERE guild_id=?", (guild_id,)
    ) as cur:
        return [r["channel_id"] for r in await cur.fetchall()]


async def add_allowed_channel(db, guild_id: int, channel_id: int):
    await db.execute(
        "INSERT OR IGNORE INTO channel_filters (guild_id, channel_id) VALUES (?, ?)",
        (guild_id, channel_id),
    )
    await db.commit()


async def remove_allowed_channel(db, guild_id: int, channel_id: int) -> bool:
    cur = await db.execute(
        "DELETE FROM channel_filters WHERE guild_id=? AND channel_id=?",
        (guild_id, channel_id),
    )
    await db.commit()
    return cur.rowcount > 0


async def clear_allowed_channels(db, guild_id: int):
    await db.execute("DELETE FROM channel_filters WHERE guild_id=?", (guild_id,))
    await db.commit()