import discord
from discord.ext import commands
import json
import os
import asyncio
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────
TOKEN = os.environ['DISCORD_TOKEN']

# Your user ID and the server owner's user ID
BOT_OWNERS = {
    615675092810334249, 713421146896203859,952049826089037894,680811905815674931
}
# ── Intents ───────────────────────────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

# ── Data helpers ──────────────────────────────────────────────────────────────
def load_json(path: str, default=None):
    if default is None:
        default = {}
    if not os.path.exists(path):
        return default
    with open(path, "r") as f:
        return json.load(f)

def save_json(path: str, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)
    # Bust the modules cache whenever a modules.json is updated
    if path.endswith("modules.json"):
        _modules_cache.clear()

bot.load_json = load_json
bot.save_json = save_json
bot.BOT_OWNERS = BOT_OWNERS

# ── Access control check ──────────────────────────────────────────────────────
async def is_allowed(ctx):
    """Returns True if the user is allowed to use bot commands."""
    # Bot owners always allowed
    if ctx.author.id in ctx.bot.BOT_OWNERS:
        return True
    # Server owner always allowed
    if ctx.guild and ctx.author.id == ctx.guild.owner_id:
        return True

    # Load allowed roles/users for this guild
    data = load_json(f"data/{ctx.guild.id}/access.json", {"users": [], "roles": []})

    if ctx.author.id in data.get("users", []):
        return True

    user_role_ids = {r.id for r in ctx.author.roles}
    if user_role_ids & set(data.get("roles", [])):
        return True

    return False

bot.is_allowed = is_allowed

# ── Module enabled check (with in-memory cache) ───────────────────────────────
_modules_cache: dict[tuple[int, str], bool] = {}

def is_module_enabled(guild_id: int, module: str) -> bool:
    key = (guild_id, module)
    if key not in _modules_cache:
        data = load_json(f"data/{guild_id}/modules.json", {})
        # Populate all keys from this guild's file in one go
        for mod, enabled in data.items():
            _modules_cache[(guild_id, mod)] = enabled
        # If the requested module wasn't in the file, default to True
        _modules_cache.setdefault(key, True)
    return _modules_cache[key]

# Internal cog key → module file key mapping
# whispers=highlights, anchors=sticky, essence=economy

bot.is_module_enabled = is_module_enabled

# ── Global check ─────────────────────────────────────────────────────────────
@bot.check
async def global_access_check(ctx):
    if ctx.guild is None:
        return False
    if ctx.author.id in bot.BOT_OWNERS or ctx.author.id == ctx.guild.owner_id:
        return True
    # Load access.json once and handle both the empty-list fast-path and
    # the full membership check without a second file read.
    data = load_json(f"data/{ctx.guild.id}/access.json", {"users": [], "roles": []})
    if not data["users"] and not data["roles"]:
        return True
    if ctx.author.id in data.get("users", []):
        return True
    user_role_ids = {r.id for r in ctx.author.roles}
    if user_role_ids & set(data.get("roles", [])):
        return True
    return False

# ── Events ────────────────────────────────────────────────────────────────────
@bot.event
async def on_ready():
    print(f"✦ Logged in as {bot.user} ({bot.user.id})")
    print(f"✦ Serving {len(bot.guilds)} guild(s)")

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        await ctx.message.delete(delay=3)
        msg = await ctx.send("✦ You don't have permission to use this bot.", delete_after=5)
    elif isinstance(error, commands.CommandNotFound):
        pass
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"✦ Missing argument: `{error.param.name}`", delete_after=8)
    else:
        raise error

# ── Load cogs ─────────────────────────────────────────────────────────────────
async def main():
    async with bot:
        for cog in ["cogs.highlights", "cogs.sticky", "cogs.economy", "cogs.economy_shop", "cogs.economy_games", "cogs.admin"]:
            try:
                await bot.load_extension(cog)
                print(f"  ✓ Loaded {cog}")
            except Exception as e:
                print(f"  ✗ Failed to load {cog}: {e}")
        await bot.start(TOKEN)

asyncio.run(main())