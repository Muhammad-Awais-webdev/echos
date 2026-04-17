import discord
from discord.ext import commands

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


def owner_only():
    async def predicate(ctx):
        if ctx.author.id in ctx.bot.BOT_OWNERS:
            return True
        if ctx.guild and ctx.author.id == ctx.guild.owner_id:
            return True
        raise commands.CheckFailure("owner_only")
    return commands.check(predicate)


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
            is_owner = (
                interaction.user.id in self.bot.BOT_OWNERS
                or interaction.user.id == interaction.guild.owner_id
            )
            if not is_owner:
                return await interaction.response.send_message(
                    f"{WC} Only the realm's keeper may alter the echoes.", ephemeral=True
                )
            cog_key = MODULE_COG_KEYS[module_name]
            self.modules_data[cog_key] = not self.modules_data.get(cog_key, True)
            self.bot.save_json(f"data/{self.guild_id}/modules.json", self.modules_data)
            self._build_buttons()
            await interaction.response.edit_message(embed=build_panel_embed(self.modules_data), view=self)
        return callback

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


class Admin(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _modules_path(self, g):       return f"data/{g}/modules.json"
    def _access_path(self, g):        return f"data/{g}/access.json"
    def _load_modules(self, g):       return self.bot.load_json(self._modules_path(g), {})
    def _load_access(self, g):        return self.bot.load_json(self._access_path(g), {"users": [], "roles": []})
    def _save_access(self, g, d):     self.bot.save_json(self._access_path(g), d)

    @commands.command(name="conduit")
    @owner_only()
    async def conduit(self, ctx):
        modules_data = self._load_modules(ctx.guild.id)
        view  = PanelView(self.bot, ctx.guild.id, modules_data)
        embed = build_panel_embed(modules_data)
        await ctx.send(embed=embed, view=view)
        await ctx.message.delete(delay=1)

    @commands.command(name="echo")
    async def echo_help(self, ctx):
        embed = discord.Embed(
            title=f"{WC} Echo Conduit {WC}",
            description=f"{CD} The echo stands ready.\nWhat you command will answer.",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.add_field(
            name=f"{HS} Conduit",
            value=(
                "```\n"
                "!conduit               Open the echo conduit\n"
                "!attuned               Reveal bound souls & vessels\n"
                "!bindsoul  @user       Bind a soul to the echo\n"
                "!bindrole  @role       Bind a vessel to the echo\n"
                "!unbindsoul @user      Release a soul\n"
                "!unbindrole @role      Release a vessel\n"
                "!xprole add @role      Allow role to earn XP\n"
                "!xprole remove @role   Remove role from XP list\n"
                "!xprole clear          Lift all XP restrictions\n"
                "!xproles               View XP-eligible roles\n"
                "```"
            ),
            inline=False,
        )
        embed.add_field(
            name=f"{WB} Whispers",
            value=(
                "```\n"
                "!whisper  <word>       Bind a whisper to the echo\n"
                "!whispers              Reveal your bound whispers\n"
                "!whisperremove <w>     Unbind a whisper\n"
                "!whisperclear          Unbind all whispers\n"
                "```"
            ),
            inline=False,
        )
        embed.add_field(
            name=f"{HS} Anchors",
            value=(
                "```\n"
                "!anchor  <msg>         Anchor an echo to this space\n"
                "!anchorremove          Release the anchor\n"
                "!anchorview            Preview the current anchor\n"
                "```"
            ),
            inline=False,
        )
        embed.add_field(
            name=f"{FD} Embers",
            value=(
                "```\n"
                "!gather                Gather embers from the echo\n"
                "!invoke                Invoke the echo for embers\n"
                "!bal  [@user]       Check ember balance\n"
                "!pay @user <n>         Offer embers to another soul\n"
                "```"
            ),
            inline=False,
        )
        embed.add_field(
            name=f"{WS} Presence",
            value=(
                "```\n"
                "!presence [@user]      Reveal your presence\n"
                "!hierarchy             Witness the resonance hierarchy\n"
                "!richest               See the ember holders\n"
                "```"
            ),
            inline=False,
        )
        embed.add_field(
            name=f"{RB} Relics",
            value=(
                "```\n"
                "!relics                Enter the reliquary\n"
                "!bind    <id>          Bind a relic with embers\n"
                "!reliquary [@user]     View bound relics\n"
                "!relicadd <p> <name>   Add a generic relic\n"
                "!relicrole @r <p>      Add a role-grant relic\n"
                "!relicboost <p> <h>    Add an XP boost relic\n"
                "!relicremove <id>      Remove a relic\n"
                "```"
            ),
            inline=False,
        )
        embed.add_field(
            name=f"{YS} Games",
            value=(
                "```\n"
                "!coinflip <bet>        Flip for embers\n"
                "!blackjack <bet>       Play blackjack\n"
                "!slots <bet>           Spin the ember reels\n"
                "!duel @user <bet>      Challenge a soul to a dice duel\n"
                "!roulette <bet>        Pull the trigger — 1-in-6 risk\n"
                "!guess <bet> <1-10>    Guess the echo's number\n"
                "!rob @user             Attempt to steal their embers\n"
                "```"
            ),
            inline=False,
        )
        embed.add_field(
            name=f"{YS} Bank",
            value=(
                "```\n"
                "!bank                  View your Bank\n"
                "!deposit               Deposit Balance\n"
                "!withdraw              Withdraw Balance\n"
                "```"
            ),
            inline=False,
        )
        embed.set_footer(text="Echo listens. Echo remembers.")
        await ctx.send(embed=embed)
        await ctx.message.delete(delay=1)

    @commands.command(name="attune")
    @owner_only()
    async def attune(self, ctx):
        await ctx.invoke(self.echo_help)

    @commands.command(name="attuned")
    @owner_only()
    async def attuned(self, ctx):
        data  = self._load_access(ctx.guild.id)
        embed = discord.Embed(
            title=f"{WC} Echo Attunement {WC}",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        users = data.get("users", [])
        roles = data.get("roles", [])
        user_mentions = [ctx.guild.get_member(uid).mention if ctx.guild.get_member(uid) else f"<@{uid}> (departed)" for uid in users]
        role_mentions = [ctx.guild.get_role(rid).mention  if ctx.guild.get_role(rid)   else f"<@&{rid}> (dissolved)" for rid in roles]
        embed.add_field(name=f"{WB} Bound Souls",    value="\n".join(user_mentions) or "None", inline=True)
        embed.add_field(name=f"{HS} Marked Vessels", value="\n".join(role_mentions) or "None", inline=True)
        embed.set_footer(text="The origin and the realm's keeper remain beyond restriction.")
        await ctx.send(embed=embed, delete_after=30)
        await ctx.message.delete(delay=1)

    @commands.command(name="bindsoul")
    @owner_only()
    async def bindsoul(self, ctx, member: discord.Member):
        data = self._load_access(ctx.guild.id)
        if member.id in data["users"]:
            return await ctx.send(f"{WC} {member.mention} is already bound.", delete_after=5)
        data["users"].append(member.id)
        self._save_access(ctx.guild.id, data)
        await ctx.send(f"{WC} {member.mention} has been bound to the echo. {WB}", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="bindrole")
    @owner_only()
    async def bindrole(self, ctx, role: discord.Role):
        data = self._load_access(ctx.guild.id)
        if role.id in data["roles"]:
            return await ctx.send(f"{WC} {role.mention} is already bound.", delete_after=5)
        data["roles"].append(role.id)
        self._save_access(ctx.guild.id, data)
        await ctx.send(f"{WC} {role.mention} has been bound to the echo. {HS}", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="unbindsoul")
    @owner_only()
    async def unbindsoul(self, ctx, member: discord.Member):
        data = self._load_access(ctx.guild.id)
        if member.id not in data["users"]:
            return await ctx.send(f"{WC} {member.mention} is not bound.", delete_after=5)
        data["users"].remove(member.id)
        self._save_access(ctx.guild.id, data)
        await ctx.send(f"{WC} {member.mention} has been unbound from the echo.", delete_after=8)
        await ctx.message.delete(delay=1)

    @commands.command(name="unbindrole")
    @owner_only()
    async def unbindrole(self, ctx, role: discord.Role):
        data = self._load_access(ctx.guild.id)
        if role.id not in data["roles"]:
            return await ctx.send(f"{WC} {role.mention} is not bound.", delete_after=5)
        data["roles"].remove(role.id)
        self._save_access(ctx.guild.id, data)
        await ctx.send(f"{WC} {role.mention} has been unbound from the echo.", delete_after=8)
        await ctx.message.delete(delay=1)

    @conduit.error
    @attune.error
    @attuned.error
    @bindsoul.error
    @bindrole.error
    @unbindsoul.error
    @unbindrole.error
    async def admin_error(self, ctx, error):
        if isinstance(error, commands.CheckFailure):
            await ctx.send(f"{WC} Only the realm's keeper may use this.", delete_after=5)
            await ctx.message.delete(delay=2)


async def setup(bot):
    await bot.add_cog(Admin(bot))
