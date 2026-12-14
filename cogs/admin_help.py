import discord
from discord.ext import commands

from .economy_utils import admin_only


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
    if module.startswith("economy"):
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
        description = "\n".join(self.pages.get(page, [])) or "Choose a page below to explore Echo's commands."
        return discord.Embed(title=f"✦ Echo Conduit · {page or 'Home'}", description=description, color=0xD0D0D0)

    async def on_timeout(self):
        try:
            await self.message.edit(view=None)
        except discord.NotFound:
            pass


class AdminHelp(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="echo")
    async def echo_help(self, ctx, page: str = ""):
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
            line = f"`{usage}`"
            if command.short_doc:
                line += f" — {command.short_doc}"
            pages.setdefault(category(command), []).append(line)
        menu = HelpMenu(ctx, pages)
        page = page.title()
        menu.message = await ctx.send(embed=menu.embed(page if page in pages else ""), view=menu)

    @commands.command(name="attune")
    @admin_only()
    async def attune(self, ctx):
        await ctx.invoke(self.echo_help)


async def setup(bot):
    await bot.add_cog(AdminHelp(bot))
