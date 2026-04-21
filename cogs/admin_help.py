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

    @commands.command(name="attune")
    @owner_only()
    async def attune(self, ctx):
        await ctx.invoke(self.echo_help)


async def setup(bot):
    await bot.add_cog(AdminHelp(bot))
