import discord
from discord.ext import commands
from .economy_utils import owner_only

FD = "<:FireDrop:1470746393160450052>"
RB = "<a:RedButterflies:1470739935903354952>"
WB = "<a:Whitebutterflies:1470742194984980480>"
WC = "<a:WhiteCrystals:1470738643000889564>"
HS = "<a:HangingStars:1470738099758956747>"
CD = "<a:Candle:1470737591291740293>"
YS = "<a:YellowSparkles:1470737619120947210>"
WS = "<a:WhiteSparkles:1470737647084245106>"


class AdminHelp(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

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
                "!bal  [@user]          Check ember balance\n"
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
                "!duel @user <bet>      Challenge a soul to a duel\n"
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
    @owner_only()
    async def attune(self, ctx):
        await ctx.invoke(self.echo_help)


async def setup(bot):
    await bot.add_cog(AdminHelp(bot))
