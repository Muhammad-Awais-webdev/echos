import discord
from discord.ext import commands

from .economy_utils import CD, FD, HS, MAX_WAGER, RB, WB, WC, WS, YS, guild_admin_only


COMMAND_GUIDE = {
    "echo": "Open the paginated command guide. Pass a page name such as `games`, `events`, or `economy` to jump there.",
    "heist": (
        "**1. Recruit** — Open a 60-second lobby. Two to five players can join. The host presses Start.\n"
        "**2. Break each seal** — Follow the rule shown above the symbols. Crew members take turns "
        "pressing one symbol each. The first seal reads left to right, the second right to left, "
        "and later seals use odd and even positions, outside-in reading, and a substitution key. "
        "A wrong symbol or timeout loses the pot.\n"
        "**3. Vote after every clear** — Cash out or risk the pot to go deeper. A tie cashes out. "
        "Payouts per eligible player are **100,000 → 250,000 → 750,000 → 1,500,000 → 3,000,000 Embers**. "
        "The final seal pays automatically.\n"
        "**Payouts** — Entry is free. Each player can collect once per hour. The server can open one lobby every two minutes."
    ),
    "ttt": "Challenge one player to button-based Tic-Tac-Toe. Players alternate turns, and the board stays visible until the match ends.",
    "connect4": "Challenge one player to Connect Four. Choose a numbered column and be the first to connect four pieces.",
    "rps": "Challenge one player to Rock Paper Scissors. Picks are private, and the first player to win two rounds wins the match.",
    "wholesome": "Draw a small, optional kindness prompt. Use Another idea for a fresh prompt, I did it for a private acknowledgment, or Dismiss to close it.",
    "words": (
        "Type a dictionary word in the channel that contains the displayed letters.\n"
        "**Rush** — Be the first to score three points.\n"
        "**Longest** — Type your entries while the round is open. Echo reacts to valid words and "
        "counts your longest one. Players with equally long entries tie.\n"
        "**Survival** — Join the lobby and wait for your turn. Watch the countdown and type a fresh "
        "word before time runs out. A timeout costs one of your two lives."
    ),
    "relics": "Open with `!shop` or `!relics`. Use the arrows to browse power-ups, eggs, and server relics. Use `!shop <key>` for item details and hatch odds. Server relics show numeric IDs.",
    "bind": "Purchase a Reliquary item with Embers. Use the item ID for server relics or the key shown by `!shop` for a charm or egg.",
    "hatch": "Hatch an egg from your Reliquary. Use `!hatch moss` or `!hatch astral` to roll for a familiar using that egg's displayed odds.",
    "pets": "View illustrated owned, equipped, and unhatched familiars. Pass an owned pet key to equip it. One equipped familiar supplies its listed daily, hourly, or luck bonus.",
    "leaderboard": "View a global ranking. Use `!leaderboard embers` for total wallet Embers or `!leaderboard xp` for progression.",
    "richest": "Show the Ember leaderboard. Add `global` to include every server record.",
    "hierarchy": "Show the progression ranking. Add `global` to compare every server record.",
    "gather": "Claim your daily Ember reward. An equipped familiar and a Dawn Medallion can improve the payout.",
    "invoke": "Claim your hourly Ember reward. An equipped familiar and a Violet Hourglass can improve the payout.",
    "bal": "View your wallet and vault balances. Mention another member to inspect their public balance.",
    "pay": "Transfer Embers from your wallet to another member.",
    "bank": "View wallet, vault, and total Ember wealth.",
    "deposit": "Move Embers from your wallet into the vault, subject to the vault limit.",
    "withdraw": "Move Embers from your vault back into your wallet.",
    "coinflip": "Wager Embers on a coin flip. A Butterfly Brooch or lucky familiar may reroll a losing result.",
    "blackjack": "Play a button-based blackjack hand against Echo using an Ember wager.",
    "slots": "Spin the Ember reels. A Butterfly Brooch or lucky familiar may reroll a losing spin.",
    "duel": "Challenge another member to an Ember duel with turn-based combat choices.",
    "roulette": "Wager Embers on a six-chamber risk game.",
    "guess": "Wager Embers and guess Echo's number from 1 to 10.",
    "rob": "Attempt to steal a portion of another member's wallet. Cooldowns and protected accounts apply.",
    "reliquary": "Browse an illustrated inventory with owned and missing relic shop items, egg and charm counts, and your familiar collection. Optionally mention another member.",
    "bounty": "Inspect the active Ember bounty on a member.",
    "bounty place": "Put Embers from your wallet toward a bounty on a member. A successful robbery can collect it.",
    "presence": "Show your XP, phase, wallet and vault. Optionally mention another member.",
    "whisper": "Save a word or phrase. Echo notifies you when it appears in eligible channels.",
    "whispers": "List your saved whispers in this server.",
    "whisperremove": "Remove one saved phrase from your whispers.",
    "whisperclear": "Remove all your saved whispers in this server.",
    "scroll": "Read Echo’s introduction to its features and find the privacy policy.",
    "attune": "Open the command guide with access to the admin entries available to you.",
    "conduit": "Open the control panel to toggle whispers, anchors, and the economy.",
    "attuned": "Show which members and roles were granted access to Echo in this server.",
    "bindsoul": "Grant one member permission to use Echo.",
    "bindrole": "Grant every holder of a role permission to use Echo.",
    "unbindsoul": "Remove a member’s direct Echo access grant.",
    "unbindrole": "Remove Echo access granted through a role.",
    "allowchannel": "Add a channel to the allowed-channel list.",
    "denychannel": "Remove a channel from the allowed-channel list.",
    "channels": "List channels allowed to use Echo.",
    "clearchannels": "Remove channel restrictions so eligible members can use Echo in every accessible channel.",
    "anchor": "Set a message Echo keeps visible at the bottom of this channel.",
    "anchorremove": "Remove the active anchor from this channel.",
    "anchorview": "Preview the active anchor and its settings.",
    "xprole": "Add or remove an XP-eligible role, or clear the role restrictions.",
    "xproles": "List the roles eligible to earn XP in this server.",
    "relicadd": "Create a server relic with an Ember price and name.",
    "relicrole": "Create a purchasable relic that grants a Discord role.",
    "relicboost": "Create a purchasable relic that doubles XP for the specified hours.",
    "relicremove": "Remove a server relic from the shop by numeric ID.",
    "resetrobcd": "Reset the robbery cooldown for a member.",
    "giveembers": "Add Embers to a member’s wallet using the specified amount.",
    "setphase": "Set a member’s phase by updating their XP.",
    "addadmin": "Owner only. Grant a user bot-wide admin access.",
    "removeadmin": "Owner only. Revoke a user’s delegated admin access.",
    "admins": "Owner only. List the current delegated admins.",
    "sql": "Owner only. Execute a SQL query against Echo’s database.",
    "backup": "Owner only. Create an SQLite snapshot and send it to the backup channel.",
    "restore": "Owner only. Replace Echo’s database with the attached SQLite backup.",
}


def category(command):
    if command.checks or (command.parent and command.parent.checks):
        return "Admin"
    if command.name == "heist":
        return "Events"
    if command.name == "wholesome":
        return "Wholesome"
    module = command.callback.__module__.split(".")[-1]
    if module in {"arcade", "economy_games"}:
        return "Games"
    if module.startswith("economy") or module == "leaderboards":
        return "Economy"
    return "Community"


class HelpMenu(discord.ui.View):
    def __init__(self, ctx, pages):
        super().__init__(timeout=180)
        self.ctx = ctx
        self.pages = pages
        for page in pages:
            button = discord.ui.Button(label=page)

            async def open_page(interaction, selected=page):
                if interaction.user.id != self.ctx.author.id:
                    return await interaction.response.send_message("Open your own menu with !echo.", ephemeral=True)
                await interaction.response.edit_message(embed=self.embed(selected), view=self)
            button.callback = open_page
            self.add_item(button)

    def embed(self, page):
        entries = self.pages.get(page, [])
        embed = discord.Embed(
            title=f"{WC} Echo Conduit · {page or 'Home'} {WC}",
            description=(
                "Choose a category below. Each entry includes its usage and purpose.\n\n"
                + " · ".join(usage for usage, _ in entries)
            ),
            color=0xD0D0D0,
        )
        for usage, detail in entries:
            embed.add_field(name=usage, value=detail, inline=False)
        return embed

    async def on_timeout(self):
        try:
            await self.message.edit(view=None)
        except discord.NotFound:
            pass


class AdminHelp(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="echo", aliases=["help"])
    async def echo_help(self, ctx, *, page: str = ""):
        """Browse Echo's command pages."""
        pages = {}
        for command in sorted(self.bot.walk_commands(), key=lambda c: c.qualified_name):
            if command.hidden:
                continue
            try:
                if not await command.can_run(ctx):
                    continue
                if command.parent and not await command.parent.can_run(ctx):
                    continue
            except commands.CheckFailure:
                continue
            usage = f"!{command.qualified_name} {command.signature}".rstrip()
            detail = COMMAND_GUIDE.get(command.qualified_name) or command.help or command.short_doc
            if not detail:
                detail = "Run this command to see its response."
            if command.name in {"coinflip", "slots", "blackjack", "roulette", "guess", "duel"}:
                detail += f"\nMaximum wager: **{MAX_WAGER:,} Embers** per player."
                if command.name != "duel":
                    detail += " `all` uses your wallet balance up to that cap."
            if command.aliases:
                aliases = ", ".join(f"`!{alias}`" for alias in command.aliases)
                detail += f"\nAliases: {aliases}"
            pages.setdefault(category(command), []).append((f"`{usage}`", detail))
        if page:
            requested = self.bot.get_command(page.removeprefix("!"))
            if requested:
                usage = f"!{requested.qualified_name} {requested.signature}".rstrip()
                for entries in pages.values():
                    for label, detail in entries:
                        if label == f"`{usage}`":
                            return await ctx.send(embed=discord.Embed(title=usage, description=detail, color=0xD0D0D0))
        for title, entries in list(pages.items()):
            if len(entries) > 15:
                pages[title] = entries[:15]
                for start in range(15, len(entries), 15):
                    pages[f"{title} {start // 15 + 1}"] = entries[start:start+15]
        menu = HelpMenu(ctx, pages)
        page = page.title()
        menu.message = await ctx.send(embed=menu.embed(page if page in pages else ""), view=menu)


    @commands.command(name="scroll")
    async def echo_scroll(self, ctx):
        embed = discord.Embed(
            title=f"{WC} The Echo Scroll {WC}",
            description=(
                f"{CD} An ancient resonance, bound to this realm.\n"
                "The Echo listens to every whisper, remembers every "
                "presence, and rewards those who answer its call.\n\n"
                "*Unravel the scroll to discover what lies within.*"
            ),
            color=discord.Color.from_rgb(208, 208, 208),
        )

        embed.add_field(
            name=f"{HS} The Conduit",
            value=(
                "The heart of the Echo. Bind souls and roles, "
                "manage access, and shape who may earn resonance "
                "within your realm."
            ),
            inline=False,
        )

        embed.add_field(
            name=f"{WB} Whispers & Anchors",
            value=(
                "Bind your chosen words to the Echo and preserve "
                "messages within the realm through anchors."
            ),
            inline=False,
        )

        embed.add_field(
            name=f"{FD} Embers",
            value=(
                "Gather **Embers**, the currency of the Echo. "
                "Earn them through activity and invocations, "
                "exchange them with others, or safeguard "
                "your fortune in the bank."
            ),
            inline=False,
        )

        embed.add_field(
            name=f"{WS} Presence & Hierarchy",
            value=(
                "Every voice leaves a trace. Rise through the "
                "resonance hierarchy, track your presence, "
                "and discover the realm's most devoted souls."
            ),
            inline=False,
        )

        embed.add_field(
            name=f"{RB} The Reliquary",
            value=(
                "Discover and bind mystical **Relics** using "
                "your Embers. Collect treasures, obtain special "
                "roles, and harness temporary XP boosts."
            ),
            inline=False,
        )

        embed.add_field(
            name=f"{YS} Games of Fate",
            value=(
                "Test your fortune through coinflips, blackjack, "
                "slots, duels, roulette, and other games of chance. "
                "Risk your Embers in pursuit of greater riches."
            ),
            inline=False,
        )

        embed.add_field(
            name=f"{HS} The Command Grimoire",
            value=(
                "Seek the knowledge of every available command.\n"
                "```!echo```"
            ),
            inline=False,
        )

        embed.add_field(
            name=f"{WB} The Sacred Covenant",
            value=(
                "The Echo respects the boundaries of its realm.\n"
                "[Read the Privacy Policy]"
                "(https://pastebin.com/7cikk1iq)"
            ),
            inline=False,
        )

        embed.set_footer(
            text="Echo listens. Echo remembers. Echo endures."
        )

        await ctx.send(embed=embed)
        await ctx.message.delete(delay=1)

    @commands.command(name="attune")
    @guild_admin_only()
    async def attune(self, ctx):
        await ctx.invoke(self.echo_help)


async def setup(bot):
    await bot.add_cog(AdminHelp(bot))
