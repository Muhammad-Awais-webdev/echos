import json
import secrets
from pathlib import Path

import discord
from discord.ext import commands, tasks
from aiohttp import web

BACKUP_SOURCE_DIR = Path(
    "/home/crafty/crafty-4/backups/"
    "a0dd8642-9141-4644-948e-7793cf35fd9c/"
    "9cd32c76-13a1-4483-a846-76f0442b50a9"
)
MC_BACKUP_CHANNEL_ID = 1541696695757185065

SERVE_HOST = "0.0.0.0"
SERVE_PORT = 8181
PUBLIC_HOST = "185.208.206.154"

STATE_PATH = Path("data/mc_backup_state.json")

WC = "<a:WhiteCrystals:1470738643000889564>"


class MCBackup(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.last_seen: str | None = None
        self.tokens: dict[str, str] = {}
        self._load_state()
        self.runner: web.AppRunner | None = None
        self.check_backups.start()

    def cog_unload(self):
        self.check_backups.cancel()

    # ── State ────────────────────────────────────────────────────────────────

    def _load_state(self):
        if not STATE_PATH.exists():
            return
        try:
            data = json.loads(STATE_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            return
        self.last_seen = data.get("last_seen")
        self.tokens = data.get("tokens", {})

    def _save_state(self):
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps({
            "last_seen": self.last_seen,
            "tokens": self.tokens,
        }))

    def _prune_tokens(self):
        existing = {p.name for p in BACKUP_SOURCE_DIR.glob("*.zip")}
        self.tokens = {t: f for t, f in self.tokens.items() if f in existing}

    # ── File server ──────────────────────────────────────────────────────────

    async def start_server(self):
        app = web.Application()
        app.router.add_get("/mc-backup/{token}", self.handle_download)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, SERVE_HOST, SERVE_PORT)
        await site.start()

    async def handle_download(self, request: web.Request) -> web.StreamResponse:
        token = request.match_info["token"]
        filename = self.tokens.get(token)
        if filename is None:
            return web.Response(status=404, text="Not found")
        path = BACKUP_SOURCE_DIR / filename
        if not path.exists():
            return web.Response(status=404, text="Backup no longer available")
        return web.FileResponse(
            path,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # ── Watcher ──────────────────────────────────────────────────────────────

    @tasks.loop(minutes=15)
    async def check_backups(self):
        zips = sorted(BACKUP_SOURCE_DIR.glob("*.zip"))
        if not zips:
            return
        latest = zips[-1]
        if latest.name == self.last_seen:
            return

        self.last_seen = latest.name
        self._prune_tokens()
        token = secrets.token_urlsafe(32)
        self.tokens[token] = latest.name
        self._save_state()

        if MC_BACKUP_CHANNEL_ID is None:
            return
        channel = self.bot.get_channel(MC_BACKUP_CHANNEL_ID)
        if channel is None:
            return

        size_mb = latest.stat().st_size / (1024 * 1024)
        url = f"http://{PUBLIC_HOST}:{SERVE_PORT}/mc-backup/{token}"
        try:
            await channel.send(
                f"{WC} New Minecraft backup ready — **{latest.name}** ({size_mb:.0f} MB)\n{url}"
            )
        except discord.Forbidden:
            print(f"[mc_backup] Missing permission to post in channel {MC_BACKUP_CHANNEL_ID}")

    @check_backups.before_loop
    async def before_check_backups(self):
        await self.bot.wait_until_ready()
        if self.runner is None:
            await self.start_server()


async def setup(bot):
    await bot.add_cog(MCBackup(bot))
