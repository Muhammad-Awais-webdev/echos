"""
migrations/0001_highlights.py — import highlights.json → highlights table.

This is a pure DATA migration; the highlights table was already created as
part of the initial schema (_SCHEMA in db.py). This script reads every
guild's highlights.json and inserts the rows into the DB.

Run standalone:
    python migrations/0001_highlights.py

Run via the runner (applies all pending migrations):
    python -m migrations.runner

Run only this migration via the runner:
    python -m migrations.runner --only 1
"""

import asyncio
import glob
import json
import os
import sys

import aiosqlite

# ── Standalone entry-point setup ──────────────────────────────────────────────
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import db as db_module  # noqa: E402

VERSION = 1
DESCRIPTION = "Import highlights.json → highlights table"

DB_PATH = db_module.DB_PATH


# ── Migration logic ───────────────────────────────────────────────────────────

async def up(conn: aiosqlite.Connection) -> None:
    """
    For each guild directory that contains highlights.json, read the file and
    insert every (guild_id, user_id, word) triple into the highlights table.

    Format of highlights.json:
        { "<user_id>": ["word1", "word2", ...], ... }

    INSERT OR IGNORE is used so the migration is safe to re-run — existing
    rows are silently skipped.
    """
    guild_dirs = [
        d for d in glob.glob(os.path.join(ROOT, "data", "*/"))
        if os.path.isdir(d) and os.path.basename(d.rstrip("/")).isdigit()
    ]

    total_inserted = 0
    total_skipped = 0

    for guild_dir in sorted(guild_dirs):
        guild_id = int(os.path.basename(guild_dir.rstrip("/")))
        hl_path = os.path.join(guild_dir, "highlights.json")

        if not os.path.exists(hl_path):
            continue

        with open(hl_path) as f:
            data: dict[str, list[str]] = json.load(f)

        guild_inserted = 0
        guild_skipped = 0

        for uid_str, words in data.items():
            user_id = int(uid_str)
            for word in words:
                word = word.strip()
                if not word:
                    continue
                # Check if already present (idempotent)
                async with conn.execute(
                    "SELECT 1 FROM highlights WHERE guild_id=? AND user_id=? AND word=?",
                    (guild_id, user_id, word),
                ) as cur:
                    exists = await cur.fetchone()

                if exists:
                    guild_skipped += 1
                else:
                    await conn.execute(
                        "INSERT INTO highlights (guild_id, user_id, word) VALUES (?, ?, ?)",
                        (guild_id, user_id, word),
                    )
                    guild_inserted += 1

        await conn.commit()
        total_inserted += guild_inserted
        total_skipped += guild_skipped
        print(
            f"     Guild {guild_id}: "
            f"{guild_inserted} inserted, {guild_skipped} already existed"
        )

    print(f"\n     Total: {total_inserted} rows inserted, {total_skipped} skipped")


# ── Standalone runner ─────────────────────────────────────────────────────────

async def _standalone():
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    conn = await aiosqlite.connect(DB_PATH)
    conn.row_factory = aiosqlite.Row

    # Ensure schema exists (safe on existing DBs — all CREATE TABLE IF NOT EXISTS)
    await conn.executescript(db_module._SCHEMA)
    await conn.commit()

    print(f"Running migration v{VERSION:04d}: {DESCRIPTION}\n")
    await up(conn)

    # Bump user_version
    await conn.executescript(f"PRAGMA user_version = {VERSION};")
    await conn.commit()
    await conn.close()

    print(f"\n✓ Done. DB is now v{VERSION}.")


if __name__ == "__main__":
    asyncio.run(_standalone())
