"""Reliquary catalogue and atomic purchases, hatches, and buffed rewards."""
import random
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass

import aiosqlite

import db
from enums import Cooldown
from .economy_utils import PAIR_MULTIPLIER, SLOT_PAYOUTS, SLOT_REELS, WORK_COOLDOWN, resolve_bet


@dataclass(frozen=True)
class Familiar:
    name: str
    rarity: str
    daily: int = 0
    hourly: int = 0
    luck: int = 0

    @property
    def effect(self):
        bonuses = [(self.daily, "daily Embers"), (self.hourly, "hourly Embers"),
                   (self.luck, "reroll chance")]
        return " · ".join(f"+{value}% {label}" for value, label in bonuses if value)


PETS = {
    "moth": Familiar("Candle Moth", "Common", hourly=10),
    "fox": Familiar("Ember Fox", "Uncommon", daily=15),
    "owl": Familiar("Sapphire Owl", "Rare", luck=12),
    "dragon": Familiar("Astral Wyrm", "Legendary", daily=20, hourly=20, luck=15),
}


@dataclass(frozen=True)
class Stock:
    name: str
    price: int
    rarity: str
    effect: str
    charges: int = 1


LUCK_BONUS = 25
SHOP = {
    "brooch": Stock("Butterfly Brooch", 3000, "Uncommon",
                    f"+{LUCK_BONUS}% chance to reroll a losing coin flip or slot spin. Lasts 5 wagers.", 5),
    "dawn": Stock("Dawn Medallion", 8000, "Rare", "Doubles your next daily `!gather` reward."),
    "glass": Stock("Violet Hourglass", 900, "Uncommon", "Doubles your next hourly `!invoke` reward."),
    "moss": Stock("Moss Egg", 20000, "Common", "A fleck of gold stirs beneath its shell."),
    "astral": Stock("Astral Egg", 75000, "Rare", "A tiny constellation shifts across its shell."),
}
EGGS = {
    "moss": {"moth": 65, "fox": 28, "owl": 6, "dragon": 1},
    "astral": {"moth": 10, "fox": 30, "owl": 50, "dragon": 10},
}


def hatch_odds(key):
    return " · ".join(f"{PETS[pet].name} {weight}%" for pet, weight in EGGS[key].items())


@asynccontextmanager
async def transaction():
    # The bot's shared connection is used by unrelated commands that commit independently.
    async with aiosqlite.connect(db.DB_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        await conn.execute("BEGIN IMMEDIATE")
        yield conn
        await conn.commit()


async def add(conn, owner, key, amount):
    await conn.execute("""
        INSERT INTO familiar_inventory(guild_id,user_id,item,quantity) VALUES (?,?,?,?)
        ON CONFLICT(guild_id,user_id,item) DO UPDATE SET quantity=quantity+excluded.quantity
    """, (*owner, key, amount))


async def consume(conn, owner, key):
    cursor = await conn.execute("""
        UPDATE familiar_inventory SET quantity=quantity-1
        WHERE guild_id=? AND user_id=? AND item=? AND quantity>0
    """, (*owner, key))
    return cursor.rowcount == 1


async def purchase(owner, key):
    item = SHOP[key]
    async with transaction() as conn:
        debit = await conn.execute("""
            UPDATE economy_users SET balance=balance-?
            WHERE guild_id=? AND user_id=? AND balance>=?
        """, (item.price, *owner, item.price))
        if debit.rowcount != 1:
            raise ValueError(f"You need **{item.price:,} Embers** in your wallet.")
        await add(conn, owner, key, item.charges)


async def companion(conn, owner):
    rows = await conn.execute_fetchall("""
        SELECT item FROM familiar_inventory WHERE guild_id=? AND user_id=? AND equipped=1
    """, owner)
    return PETS[rows[0][0]] if rows else None


async def hatch(owner, key):
    async with transaction() as conn:
        if not await consume(conn, owner, key):
            raise ValueError(f"You need a **{SHOP[key].name}**. Visit `!shop {key}`.")
        odds = EGGS[key]
        pet = random.choices(list(odds), weights=list(odds.values()), k=1)[0]
        await add(conn, owner, pet, 1)
        first = await companion(conn, owner) is None
        if first:
            await conn.execute("UPDATE familiar_inventory SET equipped=1 WHERE guild_id=? AND user_id=? AND item=?",
                               (*owner, pet))
        return pet, first


async def equip(owner, key):
    async with transaction() as conn:
        await conn.execute("UPDATE familiar_inventory SET equipped=0 WHERE guild_id=? AND user_id=? AND equipped=1", owner)
        cursor = await conn.execute("""
            UPDATE familiar_inventory SET equipped=1 WHERE guild_id=? AND user_id=? AND item=? AND quantity>0
        """, (*owner, key))
        if not cursor.rowcount:
            raise ValueError("That familiar hasn't hatched in your reliquary yet.")


async def inventory(conn, owner):
    return await conn.execute_fetchall("""
        SELECT item,quantity,equipped FROM familiar_inventory
        WHERE guild_id=? AND user_id=? AND quantity>0 ORDER BY item
    """, owner)


async def claim(owner, action, base, channel_id=0):
    daily = action == Cooldown.DAILY
    interval = 86400 if daily else WORK_COOLDOWN
    async with transaction() as conn:
        now = time.time()
        last = await db.get_cooldown(conn, *owner, action)
        exempt = await db.cooldown_exempt(conn, owner[0], action, owner[1], channel_id)
        if not exempt and now < last + interval:
            raise ValueError(f"Your next reward is ready <t:{int(last + interval)}:R>.")
        pet = await companion(conn, owner)
        bonus = (pet.daily if daily else pet.hourly) if pet else 0
        boosted = await consume(conn, owner, "dawn" if daily else "glass")
        amount = base * (2 if boosted else 1) * (100 + bonus) // 100
        await conn.execute("""
            INSERT INTO economy_users(guild_id,user_id,balance) VALUES (?,?,?)
            ON CONFLICT(guild_id,user_id) DO UPDATE SET balance=balance+excluded.balance
        """, (*owner, amount))
        if not exempt:
            await conn.execute("""
                INSERT INTO cooldowns(guild_id,user_id,action,last_used) VALUES (?,?,?,?)
                ON CONFLICT(guild_id,user_id,action) DO UPDATE SET last_used=excluded.last_used
            """, (*owner, action, now))
        rows = await conn.execute_fetchall("SELECT balance FROM economy_users WHERE guild_id=? AND user_id=?", owner)
        effects = []
        if boosted:
            effects.append(f"{SHOP['dawn' if daily else 'glass'].name} ×2")
        if bonus:
            effects.append(f"{pet.name} +{bonus}%")
        return amount, rows[0][0], " · ".join(effects)


def roll(game):
    if game == "coinflip":
        return random.choice(("Heads", "Tails")), random.choice((1, -1))
    reels = tuple(random.choice(SLOT_REELS) for _ in range(3))
    multiplier = SLOT_PAYOUTS.get(reels, 0)
    if multiplier == 0 and len(set(reels)) == 2:
        multiplier = PAIR_MULTIPLIER
    return " ┃ ".join(reels), multiplier or -1


async def play(owner, game, raw_bet):
    async with transaction() as conn:
        rows = await conn.execute_fetchall("SELECT balance FROM economy_users WHERE guild_id=? AND user_id=?", owner)
        balance = rows[0][0] if rows else 0
        bet, error = resolve_bet({"balance": balance}, raw_bet)
        if error:
            raise ValueError(error)
        if bet <= 0 or bet > balance:
            raise ValueError(f"Choose a positive wager within your **{balance:,} Ember** wallet.")
        pet = await companion(conn, owner)
        charged = await consume(conn, owner, "brooch")
        chance = (LUCK_BONUS if charged else 0) + (pet.luck if pet else 0)
        face, multiplier = roll(game)
        rerolled = multiplier < 0 and chance > 0 and random.randrange(100) < chance
        if rerolled:
            face, multiplier = roll(game)
        delta = bet // 2 if multiplier == PAIR_MULTIPLIER else bet * int(multiplier)
        await conn.execute("UPDATE economy_users SET balance=balance+? WHERE guild_id=? AND user_id=?",
                           (delta, *owner))
        return bet, face, delta, balance + delta, multiplier, chance, rerolled
