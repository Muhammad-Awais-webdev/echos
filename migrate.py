"""
migrate.py — one-time migration from JSON files → SQLite (schema v2).

Run once BEFORE starting the bot with the new code:
    python migrate.py

Safe to re-run: INSERT OR IGNORE / INSERT OR REPLACE prevent duplicates.
"""

import asyncio
import json
import os
import glob
import aiosqlite

import db as db_module
from enums import Cooldown, Permission

DB_PATH = db_module.DB_PATH


def load_json(path, default=None):
    if default is None:
        default = {}
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)


async def migrate():
    os.makedirs("data", exist_ok=True)

    conn = await aiosqlite.connect(DB_PATH)
    conn.row_factory = aiosqlite.Row
    await conn.executescript(db_module._SCHEMA)
    await conn.commit()

    guild_dirs = [
        d for d in glob.glob("data/*/")
        if os.path.isdir(d) and os.path.basename(d.rstrip("/")).isdigit()
    ]

    total_users = 0
    total_cooldowns = 0
    total_inventory = 0
    total_shop = 0
    total_xp_roles = 0
    total_modules = 0
    total_access = 0

    for guild_dir in sorted(guild_dirs):
        guild_id = int(os.path.basename(guild_dir.rstrip("/")))
        print(f"\n── Guild {guild_id} ──────────────────────────────────────")

        # ── economy_users + cooldowns + inventory ─────────────────────────────
        users_data = load_json(f"{guild_dir}economy_users.json", {})
        for uid_str, udata in users_data.items():
            user_id = int(uid_str)

            # Core stats (no cooldown columns)
            await conn.execute(
                """
                INSERT OR REPLACE INTO economy_users
                    (guild_id, user_id, xp, balance, bank_balance, messages, boost_until)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    guild_id, user_id,
                    udata.get("xp", 0),
                    udata.get("balance", 0),
                    udata.get("bank_balance", 0),
                    udata.get("messages", 0),
                    udata.get("boost_until", 0.0),
                ),
            )
            total_users += 1

            # Migrate old flat cooldown columns → cooldowns table
            for action, key in (
                (Cooldown.DAILY, "daily_last"),
                (Cooldown.WORK,  "work_last"),
                (Cooldown.ROB,   "rob_last"),
            ):
                val = udata.get(key, 0.0)
                if val:
                    await conn.execute(
                        """
                        INSERT OR REPLACE INTO cooldowns (guild_id, user_id, action, last_used)
                        VALUES (?, ?, ?, ?)
                        """,
                        (guild_id, user_id, action, float(val)),
                    )
                    total_cooldowns += 1

            # Inventory
            for item_name in udata.get("inventory", []):
                await conn.execute(
                    "INSERT INTO inventory (guild_id, user_id, name) VALUES (?, ?, ?)",
                    (guild_id, user_id, item_name),
                )
                total_inventory += 1

        await conn.commit()
        print(f"  users:      {len(users_data)}")

        # ── shop_items ────────────────────────────────────────────────────────
        shop_data = load_json(f"{guild_dir}economy_shop.json", {"items": {}})
        items = shop_data.get("items", {})
        for _, item in items.items():
            await conn.execute(
                "INSERT INTO shop_items "
                "(guild_id, name, price, type, role_id, boost_hours) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    guild_id,
                    item["name"],
                    item["price"],
                    item.get("type", "item"),
                    item.get("role_id"),
                    item.get("hours"),          # old key → boost_hours column
                ),
            )
            total_shop += 1
        await conn.commit()
        print(f"  shop items: {len(items)}")

        # ── xp_roles ─────────────────────────────────────────────────────────
        xp_roles = load_json(f"{guild_dir}xp_roles.json", [])
        for role_id in xp_roles:
            await conn.execute(
                "INSERT OR IGNORE INTO xp_roles (guild_id, role_id) VALUES (?, ?)",
                (guild_id, role_id),
            )
            total_xp_roles += 1
        await conn.commit()
        print(f"  xp_roles:   {len(xp_roles)}")

        # ── modules ───────────────────────────────────────────────────────────
        modules_data = load_json(f"{guild_dir}modules.json", {})
        for module, enabled in modules_data.items():
            await conn.execute(
                "INSERT OR REPLACE INTO modules (guild_id, module, enabled) VALUES (?, ?, ?)",
                (guild_id, module, int(bool(enabled))),
            )
            total_modules += 1
        await conn.commit()
        print(f"  modules:    {len(modules_data)}")

        # ── access → permissions / permission_grants ──────────────────────────
        access_data = load_json(f"{guild_dir}access.json", {"users": [], "roles": []})
        user_ids = access_data.get("users", [])
        role_ids = access_data.get("roles", [])

        if user_ids or role_ids:
            await conn.execute(
                "INSERT OR IGNORE INTO permissions (guild_id, name) VALUES (?, ?)",
                (guild_id, Permission.USE_BOT),
            )
            await conn.commit()
            async with conn.execute(
                "SELECT id FROM permissions WHERE guild_id=? AND name=?",
                (guild_id, Permission.USE_BOT),
            ) as cur:
                perm_id = (await cur.fetchone())["id"]

            for uid in user_ids:
                await conn.execute(
                    "INSERT OR IGNORE INTO permission_grants "
                    "(permission_id, grantee_type, grantee_id) VALUES (?, 'user', ?)",
                    (perm_id, uid),
                )
                total_access += 1
            for rid in role_ids:
                await conn.execute(
                    "INSERT OR IGNORE INTO permission_grants "
                    "(permission_id, grantee_type, grantee_id) VALUES (?, 'role', ?)",
                    (perm_id, rid),
                )
                total_access += 1
            await conn.commit()

        print(f"  access:     {len(user_ids)} users, {len(role_ids)} roles")

    await conn.close()

    print("\n────────────────────────────────────────────────────────")
    print("✓ Migration complete.")
    print(f"  economy_users : {total_users}")
    print(f"  cooldowns     : {total_cooldowns}")
    print(f"  inventory     : {total_inventory}")
    print(f"  shop_items    : {total_shop}")
    print(f"  xp_roles      : {total_xp_roles}")
    print(f"  modules       : {total_modules}")
    print(f"  access grants : {total_access}")
    print(f"\n  DB saved to: {DB_PATH}")


if __name__ == "__main__":
    asyncio.run(migrate())
