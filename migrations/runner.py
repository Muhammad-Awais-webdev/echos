"""
migrations/runner.py — versioned migration runner.

Uses SQLite's built-in PRAGMA user_version to track which migrations have
been applied. Each migration file is a Python module that exposes:

    VERSION: int          — the version this migration brings the DB *to*
    DESCRIPTION: str      — human-readable summary
    async def up(conn)    — apply the migration

Usage
-----
Run all pending migrations (from cwd = project root):

    python -m migrations.runner

Run a single, specific migration file directly:

    python migrations/0001_highlights.py

How versioning works
--------------------
SQLite stores a free integer in the database header via PRAGMA user_version.
The runner reads it, then applies every migration whose VERSION is greater
than the current version, in ascending order.

After each migration, user_version is bumped immediately — so a partial run
is always safe to resume.
"""

import asyncio
import importlib
import os
import sys

import aiosqlite

# ── Locate project root so imports work from any cwd ─────────────────────────
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import db as db_module  # noqa: E402  (needs sys.path fix above)

DB_PATH = db_module.DB_PATH

# ── Collect migrations ────────────────────────────────────────────────────────

MIGRATIONS_DIR = os.path.dirname(os.path.abspath(__file__))


def _discover_migrations() -> list:
    """
    Return a sorted list of (version, module_name) tuples for every
    migration file matching the pattern NNNN_*.py in this directory.
    """
    found = []
    for fname in os.listdir(MIGRATIONS_DIR):
        if fname.startswith("_") or not fname.endswith(".py"):
            continue
        stem = fname[:-3]  # strip .py
        parts = stem.split("_", 1)
        if not parts[0].isdigit():
            continue
        version = int(parts[0])
        found.append((version, f"migrations.{stem}"))
    found.sort(key=lambda x: x[0])
    return found


# ── Runner ────────────────────────────────────────────────────────────────────

async def run_all():
    """Apply every migration whose VERSION > current user_version."""
    os.makedirs("data", exist_ok=True)
    conn = await aiosqlite.connect(DB_PATH)
    conn.row_factory = aiosqlite.Row

    # Bootstrap the schema so the DB file is valid even on a fresh install.
    await conn.executescript(db_module._SCHEMA)
    await conn.commit()

    async with conn.execute("PRAGMA user_version") as cur:
        row = await cur.fetchone()
    current_version: int = row[0]

    migrations = _discover_migrations()
    pending = [(v, mod) for v, mod in migrations if v > current_version]

    if not pending:
        print(f"✓ DB is up to date (version {current_version}). Nothing to do.")
        await conn.close()
        return

    print(f"  DB version : {current_version}")
    print(f"  Pending    : {len(pending)} migration(s)\n")

    for version, module_name in pending:
        mod = importlib.import_module(module_name)
        desc = getattr(mod, "DESCRIPTION", module_name)
        print(f"  ── v{version:04d}  {desc}")
        await mod.up(conn)
        # Bump version immediately so a crash mid-run doesn't re-apply earlier migrations.
        await conn.executescript(f"PRAGMA user_version = {version};")
        await conn.commit()
        print(f"     ✓ applied — DB is now v{version}")

    await conn.close()
    print(f"\n✓ All migrations applied. DB is now v{version}.")


async def run_one(version: int):
    """Apply a single migration by version number, regardless of current DB version."""
    os.makedirs("data", exist_ok=True)
    conn = await aiosqlite.connect(DB_PATH)
    conn.row_factory = aiosqlite.Row

    await conn.executescript(db_module._SCHEMA)
    await conn.commit()

    migrations = _discover_migrations()
    match = next(((v, m) for v, m in migrations if v == version), None)
    if not match:
        print(f"✗ No migration found with version {version}.")
        await conn.close()
        return

    v, module_name = match
    mod = importlib.import_module(module_name)
    desc = getattr(mod, "DESCRIPTION", module_name)
    print(f"  Running v{v:04d}  {desc}")
    await mod.up(conn)
    await conn.executescript(f"PRAGMA user_version = {v};")
    await conn.commit()
    await conn.close()
    print(f"\n✓ Migration v{v:04d} applied. DB is now v{v}.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Echos DB migration runner")
    parser.add_argument(
        "--only",
        type=int,
        metavar="VERSION",
        help="Run only this specific migration version (e.g. --only 1)",
    )
    args = parser.parse_args()

    if args.only:
        asyncio.run(run_one(args.only))
    else:
        asyncio.run(run_all())
