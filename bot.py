import discord
from discord.ext import commands
import json
import os
import asyncio
from dotenv import load_dotenv

import db as database
from enums import Permission

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────
TOKEN = os.environ['DISCORD_TOKEN']

BOT_OWNERS = {
    615675092810334249, # Bella
    713421146896203859, # Sear
    952049826089037894, # Cyclone
    680811905815674931,  # Midnight
    324442386816172035  # Mystic
}

# ── Intents ───────────────────────────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)
bot.BOT_OWNERS = BOT_OWNERS

# ── JSON helpers (kept for highlights + sticky only) ──────────────────────────
def load_json(path: str, default=None):
    if default is None:
        default = {}
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)

def save_json(path: str, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)

bot.load_json = load_json
bot.save_json = save_json

# ── Global check ─────────────────────────────────────────────────────────────
@bot.check
async def global_access_check(ctx):
    if ctx.guild is None:
        return False
    if ctx.author.id in bot.BOT_OWNERS or ctx.author.id == ctx.guild.owner_id:
        return True
    allowed_channels = await database.get_allowed_channels(bot.db, ctx.guild.id)
    if allowed_channels and ctx.channel.id not in allowed_channels:
        return False
    role_ids = [r.id for r in ctx.author.roles]
    return await database.has_permission(
        bot.db, ctx.guild.id, Permission.USE_BOT, ctx.author.id, role_ids
    )

# ── Events ────────────────────────────────────────────────────────────────────
@bot.event
async def on_ready():
    print(f"✦ Logged in as {bot.user} ({bot.user.id})")
    print(f"✦ Serving {len(bot.guilds)} guild(s)")

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        await ctx.message.delete(delay=3)
        await ctx.send("✦ You don't have permission to use this bot.", delete_after=5)
    elif isinstance(error, commands.CommandNotFound):
        pass
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"✦ Missing argument: `{error.param.name}`", delete_after=8)
    else:
        raise error

# ── Load cogs ─────────────────────────────────────────────────────────────────
_COGS = [
    "cogs.whispers",
    "cogs.sticky",
    "cogs.economy_xp",
    "cogs.economy_wallet",
    "cogs.economy_games",
    "cogs.economy_shop",
    "cogs.admin",
    "cogs.admin_help",
    "cogs.mc_backup",
]

async def main():
    async with bot:
        await database.init_db(bot)
        for cog in _COGS:
            try:
                await bot.load_extension(cog)
                print(f"  ✓ Loaded {cog}")
            except Exception as e:
                print(f"  ✗ Failed to load {cog}: {e}")
        await bot.start(TOKEN)

asyncio.run(main())