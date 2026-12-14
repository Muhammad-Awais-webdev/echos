import os
import re
import datetime
import discord
import aiosqlite
from discord.ext import commands, tasks
import db as database
from enums import Permission, GranteeType, Cooldown
from .economy_utils import UNIVERSAL_OWNER, admin_only, is_admin, owner_only

DB_BACKUP_CHANNEL_ID = 1541688764361875476

COOLDOWN_COMMANDS = {
    "gather": Cooldown.DAILY, "invoke": Cooldown.WORK, "rob": Cooldown.ROB,
    "heist": Cooldown.HEIST, "heist-payout": Cooldown.HEIST_PAYOUT,
}

MODULES = ["whispers", "anchors", "essence"]

MODULE_DESCRIPTIONS = {
    "whispers": "Whispers — Echo alerts when your chosen echoes awaken",
    "anchors":  "Anchors — Bind messages so they remain tethered below",
    "essence":  "Essence — Growth, presence, identity, and exchange",
}

MODULE_COG_KEYS = {
    "whispers": "highlights",
    "anchors":  "sticky",
    "essence":  "economy",
}

FD = "<:FireDrop:1470746393160450052>"
RB = "<a:RedButterflies:1470739935903354952>"
WB = "<a:Whitebutterflies:1470742194984980480>"
WC = "<a:WhiteCrystals:1470738643000889564>"
HS = "<a:HangingStars:1470738099758956747>"
CD = "<a:Candle:1470737591291740293>"
YS = "<a:YellowSparkles:1470737619120947210>"
WS = "<a:WhiteSparkles:1470737647084245106>"


def build_panel_embed(modules_data: dict) -> discord.Embed:
    embed = discord.Embed(
        title=f"{WC} Echo Control Panel {WC}",
        description=(
            "Command the echoes that linger within this realm.\n"
            "Your choices will ripple through the silence instantly."
        ),
        color=discord.Color.from_rgb(208, 208, 208),
    )
    icons = {"whispers": WB, "anchors": HS, "essence": FD}
    for mod, desc in MODULE_DESCRIPTIONS.items():
        cog_key = MODULE_COG_KEYS[mod]
        enabled = modules_data.get(cog_key, True)
        status  = f"{WS} Awakened" if enabled else f"{CD} Silenced"
        embed.add_field(name=f"{icons[mod]} {desc}", value=status, inline=False)
    embed.set_footer(text="Only the realm's keeper may alter the echoes.")
    return embed


class PanelView(discord.ui.View):
    def __init__(self, bot, guild_id, modules_data):
        super().__init__(timeout=120)
        self.bot          = bot
        self.guild_id     = guild_id
        self.modules_data = modules_data
        self._build_buttons()

    def _build_buttons(self):
        self.clear_items()
        for mod in MODULES:
            cog_key = MODULE_COG_KEYS[mod]
            enabled = self.modules_data.get(cog_key, True)
            label   = f"{'✓' if enabled else '✗'} {mod.capitalize()}"
            style   = discord.ButtonStyle.success if enabled else discord.ButtonStyle.danger
            btn     = discord.ui.Button(label=label, style=style, custom_id=f"toggle_{mod}")
            btn.callback = self._make_callback(mod)
            self.add_item(btn)

    def _make_callback(self, module_name):
        async def callback(interaction: discord.Interaction):
            if not await is_admin(self.bot, interaction.user.id):
                return await interaction.response.send_message(
                    f"{WC} Only the realm's keeper may alter the echoes.", ephemeral=True
                )
            cog_key = MODULE_COG_KEYS[module_name]
            new_val = not self.modules_data.get(cog_key, True)
            self.modules_data[cog_key] = new_val
            await database.set_module_enabled(self.bot.db, self.guild_id, cog_key, new_val)
            self._build_buttons()
            await interaction.response.edit_message(
                embed=build_panel_embed(self.modules_data), view=self
            )
        return callback

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


class Admin(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.daily_db_backup.start()

    def cog_unload(self):
        self.daily_db_backup.cancel()

    # ── Module panel ──────────────────────────────────────────────────────────

    @commands.command()
    @owner_only()
    async def addadmin(self, ctx, user: discord.User):
        """Grant global Echo admin access."""
        if user.bot or user.id == UNIVERSAL_OWNER:
            return await ctx.send("Choose another human account.")
        await self.bot.db.execute(
            "INSERT INTO bot_admins VALUES (?,1) ON CONFLICT(user_id) DO UPDATE SET active=1",
            (user.id,),
        )
        await self.bot.db.commit()
        await ctx.send(f"{user} has Echo admin access.")

    @commands.command()
    @owner_only()
    async def removeadmin(self, ctx, user: discord.Object):
        """Revoke global Echo admin access by mention or ID."""
        if user.id == UNIVERSAL_OWNER:
            return await ctx.send("That account is the universal owner.")
        await self.bot.db.execute("UPDATE bot_admins SET active=0 WHERE user_id=?", (user.id,))
        await self.bot.db.commit()
        await ctx.send(f"Account {user.id} has no delegated admin access.")

    @commands.command()
    @owner_only()
    async def admins(self, ctx):
        """List Echo admins."""
        rows = await self.bot.db.execute_fetchall("SELECT user_id FROM bot_admins WHERE active ORDER BY user_id")
        for start in range(0, max(1, len(rows)), 50):
            names = " ".join(f"<@{row[0]}>" for row in rows[start:start + 50])
            await ctx.send(f"Echo admins: {names or 'none'}", allowed_mentions=discord.AllowedMentions.none())

    @commands.command(aliases=["cd"], usage="<reset|off|on> <command> [@player|#channel|here|server]")
    @admin_only()
    async def cooldown(self, ctx, mode: str = "", command: str = "", scope: str = ""):
        """Clear a timer or manage cooldown exemptions."""
        mode = mode.lower()
        name = command.lower().removeprefix("!")
        action = COOLDOWN_COMMANDS.get(name)
        if action is None or mode not in {"reset", "off", "on"}:
            return await ctx.send(
                "Use `!cooldown <reset|off|on> <command> [@player|#channel|here|server]`.\n"
                "Commands: `gather`, `invoke`, `rob`, `heist` (lobby), `heist-payout`."
            )

        if not scope:
            scope = "server" if action == Cooldown.HEIST else ctx.author.mention
        if scope.lower() == "server":
            kind, target_id, label = "server", 0, "this server"
        elif scope.lower() == "here":
            kind, target_id, label = "channel", ctx.channel.id, ctx.channel.mention
        elif channel := re.fullmatch(r"<#([0-9]+)>", scope):
            target = ctx.guild.get_channel_or_thread(int(channel[1]))
            if target is None:
                return await ctx.send("Choose a channel in this server.")
            kind, target_id, label = "channel", target.id, target.mention
        else:
            try:
                member = await commands.MemberConverter().convert(ctx, scope)
            except commands.MemberNotFound:
                return await ctx.send("Use a player mention, a channel mention, `here`, or `server`.")
            kind, target_id, label = "player", member.id, member.mention

        conn = self.bot.db
        if mode == "reset":
            if kind == "channel":
                return await ctx.send("These timers are shared across channels. Use `off` to exempt this channel, or reset a player or the server.")
            if action == Cooldown.HEIST and kind == "player":
                return await ctx.send("The lobby timer is shared by the server. Reset it with `!cooldown reset heist server` or exempt the player with `off`.")
            user_filter = " AND user_id=?" if kind == "player" else ""
            params = (ctx.guild.id, target_id) if kind == "player" else (ctx.guild.id,)
            if action == Cooldown.HEIST_PAYOUT:
                # Keep the event receipts so a completed run cannot pay twice.
                await conn.execute("UPDATE heist_rewards SET awarded_at=0 WHERE guild_id=?" + user_filter, params)
            else:
                await conn.execute("DELETE FROM cooldowns WHERE guild_id=? AND action=?" + user_filter,
                                   (ctx.guild.id, action, *params[1:]))
            result = f"Cleared the `{name}` cooldown for {label}."
        elif mode == "off":
            await conn.execute("INSERT OR IGNORE INTO cooldown_exemptions VALUES (?,?,?,?)",
                               (ctx.guild.id, action, kind, target_id))
            result = f"`{name}` now bypasses its cooldown for {label}."
        else:
            await conn.execute("DELETE FROM cooldown_exemptions WHERE guild_id=? AND action=? AND scope=? AND target_id=?",
                               (ctx.guild.id, action, kind, target_id))
            result = f"Removed the `{name}` exemption for {label}. Other exemptions can still apply."
        await conn.commit()
        await ctx.send(result, allowed_mentions=discord.AllowedMentions.none())

    @commands.command(name="conduit")
    @admin_only()
    async def conduit(self, ctx):
        modules_data = await database.get_all_modules(self.bot.db, ctx.guild.id)
        view  = PanelView(self.bot, ctx.guild.id, modules_data)
        embed = build_panel_embed(modules_data)
        await ctx.send(embed=embed, view=view)
        await ctx.message.delete(delay=1)

    # ── Access / permissions ──────────────────────────────────────────────────

    @commands.command(name="attuned")
    @admin_only()
    async def attuned(self, ctx):
        grants = await database.get_permission_grants(self.bot.db, ctx.guild.id, Permission.USE_BOT)
        embed  = discord.Embed(
            title=f"{WC} Echo Attunement {WC}",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        user_mentions = [
            ctx.guild.get_member(uid).mention if ctx.guild.get_member(uid) else f"<@{uid}> (departed)"
            for uid in grants["users"]
        ]
        role_mentions = [
            ctx.guild.get_role(rid).mention if ctx.guild.get_role(rid) else f"<@&{rid}> (dissolved)"
            for rid in grants["roles"]
        ]
        embed.add_field(name=f"{WB} Bound Souls",    value="\n".join(user_mentions) or "None", inline=True)
        embed.add_field(name=f"{HS} Marked Vessels", value="\n".join(role_mentions) or "None", inline=True)
        embed.set_footer(text="The origin and the realm's keeper remain beyond restriction.")
        await ctx.send(embed=embed, delete_after=30)
        await ctx.message.delete(delay=1)

    @commands.command(name="bindsoul")
    @admin_only()
    async def bindsoul(self, ctx, member: discord.Member):
        grants = await database.get_permission_grants(self.bot.db, ctx.guild.id, Permission.USE_BOT)
        if member.id in grants["users"]:
            return await ctx.send(f"{WC} {member.mention} is already bound.", delete_after=5)
        await database.grant_permission(self.bot.db, ctx.guild.id, Permission.USE_BOT, GranteeType.USER, member.id)
        await ctx.send(f"{WC} {member.mention} has been bound to the echo. {WB}", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="bindrole")
    @admin_only()
    async def bindrole(self, ctx, role: discord.Role):
        grants = await database.get_permission_grants(self.bot.db, ctx.guild.id, Permission.USE_BOT)
        if role.id in grants["roles"]:
            return await ctx.send(f"{WC} {role.mention} is already bound.", delete_after=5)
        await database.grant_permission(self.bot.db, ctx.guild.id, Permission.USE_BOT, GranteeType.ROLE, role.id)
        await ctx.send(f"{WC} {role.mention} has been bound to the echo. {HS}", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="unbindsoul")
    @admin_only()
    async def unbindsoul(self, ctx, member: discord.Member):
        revoked = await database.revoke_permission(self.bot.db, ctx.guild.id, Permission.USE_BOT, GranteeType.USER, member.id)
        if not revoked:
            return await ctx.send(f"{WC} {member.mention} is not bound.", delete_after=5)
        await ctx.send(f"{WC} {member.mention} has been unbound from the echo.", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="unbindrole")
    @admin_only()
    async def unbindrole(self, ctx, role: discord.Role):
        revoked = await database.revoke_permission(self.bot.db, ctx.guild.id, Permission.USE_BOT, GranteeType.ROLE, role.id)
        if not revoked:
            return await ctx.send(f"{WC} {role.mention} is not bound.", delete_after=5)
        await ctx.send(f"{WC} {role.mention} has been unbound from the echo.", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="sql")
    @owner_only()
    async def run_sql(self, ctx, *, query: str):
        """Run a raw SQL query directly."""
        # Clean up code blocks if present
        if query.startswith("```sql"):
            query = query[6:]
        elif query.startswith("```"):
            query = query[3:]
        if query.endswith("```"):
            query = query[:-3]
        query = query.strip()
        
        try:
            if query.lower().startswith("select") or query.lower().startswith("pragma"):
                async with self.bot.db.execute(query) as cur:
                    rows = await cur.fetchall()
                if not rows:
                    await ctx.send(f"{WC} Query executed successfully. No rows returned.", delete_after=10)
                    await ctx.message.delete(delay=1)
                    return
                
                # Format the output into a code block, limiting rows to prevent exceeding Discord limits
                msg = "```\n"
                for row in rows[:15]:
                    msg += str(dict(row)) + "\n"
                if len(rows) > 15:
                    msg += f"... and {len(rows) - 15} more rows."
                msg += "```"
                await ctx.send(msg, delete_after=10)
            else:
                cur = await self.bot.db.execute(query)
                await self.bot.db.commit()
                await ctx.send(f"{WC} Query executed successfully. Rows affected: {cur.rowcount}", delete_after=10)
        except Exception as e:
            await ctx.send(f"{WC} Error executing query:\n```py\n{e}\n```", delete_after=10)
        
        try:
            await ctx.message.delete(delay=1)
        except:
            pass

    # ── Backup / Restore ──────────────────────────────────────────────────────

    @commands.command(name="backup")
    @owner_only()
    async def backup(self, ctx):
        backup_path = "data/echos_backup.db"
        async with aiosqlite.connect(backup_path) as dest:
            await self.bot.db.backup(dest)
        channel = self.bot.get_channel(DB_BACKUP_CHANNEL_ID) or ctx.channel
        try:
            await channel.send(
                f"{WC} Database backup ready (requested by {ctx.author.mention}).",
                file=discord.File(backup_path, filename="echos_backup.db"),
            )
        except discord.Forbidden:
            return await ctx.send(
                f"{WC} Backup created, but I lack permission to post in {channel.mention} "
                f"(need Attach Files there).",
                delete_after=15,
            )
        if channel.id != ctx.channel.id:
            await ctx.send(f"{WC} Backup sent to {channel.mention}.", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="restore")
    @owner_only()
    async def restore(self, ctx):
        if not ctx.message.attachments:
            return await ctx.send(f"{WC} Attach a `.db` file to restore.", delete_after=8)
        att = ctx.message.attachments[0]
        if not att.filename.endswith(".db"):
            return await ctx.send(f"{WC} Only `.db` files are accepted.", delete_after=8)

        restore_path = "data/echos_restore.db"
        await att.save(restore_path)

        with open(restore_path, "rb") as f:
            header = f.read(16)
        if not header.startswith(b"SQLite format 3"):
            os.remove(restore_path)
            return await ctx.send(f"{WC} Invalid SQLite file.", delete_after=8)

        async with aiosqlite.connect(restore_path) as src:
            await src.backup(self.bot.db)
        os.remove(restore_path)
        await self.bot.db.executescript(database._SCHEMA)

        await ctx.send(f"{WC} Database restored successfully. {WB}", delete_after=10)
        await ctx.message.delete(delay=1)

    @tasks.loop(time=datetime.time(hour=0, minute=0))
    async def daily_db_backup(self):
        channel = self.bot.get_channel(DB_BACKUP_CHANNEL_ID)
        if channel is None:
            return
        date_str = datetime.datetime.now().strftime("%Y-%m-%d")
        backup_path = "data/echos_daily_backup.db"
        async with aiosqlite.connect(backup_path) as dest:
            await self.bot.db.backup(dest)
        try:
            await channel.send(
                f"{WC} Daily database backup — {date_str}",
                file=discord.File(backup_path, filename=f"echos_{date_str}.db"),
            )
        except discord.Forbidden:
            print(f"[daily_db_backup] Missing permission to post in channel {DB_BACKUP_CHANNEL_ID}")

    @daily_db_backup.before_loop
    async def before_daily_db_backup(self):
        await self.bot.wait_until_ready()

    # ── Channel whitelist ─────────────────────────────────────────────────────

    @commands.command(name="allowchannel")
    @admin_only()
    async def allowchannel(self, ctx, channel: discord.TextChannel):
        await database.add_allowed_channel(self.bot.db, ctx.guild.id, channel.id)
        await ctx.send(f"{WC} {channel.mention} added to allowed channels. {WB}", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="denychannel")
    @admin_only()
    async def denychannel(self, ctx, channel: discord.TextChannel):
        removed = await database.remove_allowed_channel(self.bot.db, ctx.guild.id, channel.id)
        if not removed:
            return await ctx.send(f"{WC} {channel.mention} is not in the allowed list.", delete_after=5)
        await ctx.send(f"{WC} {channel.mention} removed from allowed channels.", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="channels")
    @admin_only()
    async def channels(self, ctx):
        allowed = await database.get_allowed_channels(self.bot.db, ctx.guild.id)
        embed = discord.Embed(
            title=f"{WC} Allowed Channels {WC}",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        if not allowed:
            embed.description = "All channels are allowed."
        else:
            mentions = []
            for cid in allowed:
                ch = ctx.guild.get_channel(cid)
                mentions.append(ch.mention if ch else f"<#{cid}> (deleted)")
            embed.description = "\n".join(mentions)
        embed.set_footer(text="Empty list = all channels allowed. Owners bypass this.")
        await ctx.send(embed=embed, delete_after=20)
        await ctx.message.delete(delay=1)

    @commands.command(name="clearchannels")
    @admin_only()
    async def clearchannels(self, ctx):
        await database.clear_allowed_channels(self.bot.db, ctx.guild.id)
        await ctx.send(f"{WC} Channel restrictions cleared. All channels now allowed.", delete_after=8)
        await ctx.message.delete(delay=1)

    @conduit.error
    @attuned.error
    @bindsoul.error
    @bindrole.error
    @unbindsoul.error
    @unbindrole.error
    @run_sql.error
    @backup.error
    @restore.error
    @allowchannel.error
    @denychannel.error
    @channels.error
    @clearchannels.error
    async def admin_error(self, ctx, error):
        if isinstance(error, commands.CheckFailure):
            await ctx.send(f"{WC} Only the realm's keeper may use this.", delete_after=5)
            await ctx.message.delete(delay=2)


async def setup(bot):
    await bot.add_cog(Admin(bot))