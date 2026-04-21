import discord
from discord.ext import commands
from collections import Counter
from typing import Optional
import time

from .economy_utils import (
    MODULE, BOOST_MULTIPLIER,
    FD, RB, WB, WC, CD, YS, WS,
    owner_only, EconomyData, parse_amount
)


class ReliquaryShop(commands.Cog, EconomyData):
    def __init__(self, bot):
        commands.Cog.__init__(self)
        EconomyData.__init__(self, bot)
        self.bot = bot

    @commands.command(name="relics")
    async def relics(self, ctx):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        shop  = self._load_shop(ctx.guild.id)
        items = shop.get("items", {})
        if not items:
            return await ctx.send(f"{WC} The reliquary is empty. The keeper may add relics.")
        embed = discord.Embed(
            title=f"{RB} Relic Exchange {WB}",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        type_icons = {"item": WC, "role": WB, "boost": YS}
        for item_id, item in items.items():
            t    = item.get("type", "item")
            icon = type_icons.get(t, WC)
            sub  = ""
            if t == "role":
                role = ctx.guild.get_role(item.get("role_id", 0))
                sub  = f"\nGrants: {role.mention if role else '`Unknown Role`'}"
            elif t == "boost":
                sub = f"\nEffect: **{BOOST_MULTIPLIER}× XP** for **{item.get('hours', 24)}h**"
            embed.add_field(
                name=f"{icon} {item['name']}",
                value=f"Cost: {FD} **{item['price']:,} Embers**\n`ID: {item_id}`{sub}",
                inline=False,
            )
        embed.set_footer(text="Use !bind <id> to bind a relic. The echo awaits your choice.")
        await ctx.send(embed=embed)

    @commands.command(name="bind")
    async def bind(self, ctx, item_id: str):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        shop  = self._load_shop(ctx.guild.id)
        items = shop.get("items", {})
        if item_id not in items:
            return await ctx.send(f"✦ No relic with ID `{item_id}`. Check `!relics`.")
        item = items[item_id]
        user = self._get_user(ctx.guild.id, ctx.author.id)
        if user.get("balance", 0) < item["price"]:
            return await ctx.send(
                f"✦ Not enough Embers. Need **{item['price']:,}**, you hold **{user.get('balance',0):,}**."
            )
        user["balance"] -= item["price"]
        t = item.get("type", "item")

        if t == "role":
            role = ctx.guild.get_role(item.get("role_id", 0))
            if role is None:
                return await ctx.send("✦ The bound role no longer exists. Speak to the keeper.")
            try:
                await ctx.author.add_roles(role, reason="Relic purchase")
            except discord.Forbidden:
                return await ctx.send("✦ The echo lacks permission to grant this vessel.")
            user.setdefault("inventory", []).append(item["name"])
            self._save_user(ctx.guild.id, ctx.author.id, user)
            await ctx.send(f"{WB} **{item['name']}** bound. The vessel {role.mention} is now yours. {FD}")

        elif t == "boost":
            hours         = item.get("hours", 24)
            now           = time.time()
            current_until = user.get("boost_until", 0)
            user["boost_until"] = max(current_until, now) + hours * 3600
            user.setdefault("inventory", []).append(item["name"])
            self._save_user(ctx.guild.id, ctx.author.id, user)
            await ctx.send(
                f"{YS} **{item['name']}** activated. Your essence flows at **{BOOST_MULTIPLIER}×** for **{hours}h**. {WS}"
            )

        else:
            user.setdefault("inventory", []).append(item["name"])
            self._save_user(ctx.guild.id, ctx.author.id, user)
            await ctx.send(f"{WC} **{item['name']}** has been bound to you for {FD} **{item['price']:,} Embers**. {RB}")

    @commands.command(name="reliquary")
    async def reliquary(self, ctx, member: Optional[discord.Member] = None):
        if not self.bot.is_module_enabled(ctx.guild.id, MODULE):
            return
        target = member or ctx.author
        user   = self._get_user(ctx.guild.id, target.id)
        inv    = user.get("inventory", [])
        if not inv:
            return await ctx.send(f"✦ **{target.display_name}**'s reliquary is empty.")
        counts = Counter(inv)
        lines  = [f"{WC} `×{c}` {n}" for n, c in counts.items()]
        embed  = discord.Embed(
            title=f"{RB} Relics of {target.display_name} {WB}",
            description="\n".join(lines),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Echo remembers what you carry.")
        await ctx.send(embed=embed)

    @commands.command(name="relicadd")
    @owner_only()
    async def relic_add(self, ctx, price: str, *, name: str):
        amount, err = parse_amount(price)
        if err:
            return await ctx.send(err)
        if amount <= 0:
            return await ctx.send("✦ Price must be positive.")
        shop    = self._load_shop(ctx.guild.id)
        item_id = str(shop.get("next_id", 1))
        shop["items"][item_id] = {"name": name, "price": amount, "type": "item"}
        shop["next_id"]        = int(item_id) + 1
        self._save_shop(ctx.guild.id, shop)
        await ctx.send(f"{WC} Added **{name}** to the reliquary for {FD} **{amount:,}** (ID: `{item_id}`).")  

    @commands.command(name="relicrole")
    @owner_only()
    async def relic_role(self, ctx, role: discord.Role, price: int, *, name: str = ""):
        if price <= 0:
            return await ctx.send("✦ Price must be positive.")
        display = name or role.name
        shop    = self._load_shop(ctx.guild.id)
        item_id = str(shop.get("next_id", 1))
        shop["items"][item_id] = {"name": display, "price": price, "type": "role", "role_id": role.id}
        shop["next_id"]        = int(item_id) + 1
        self._save_shop(ctx.guild.id, shop)
        await ctx.send(
            f"{WB} Added role relic **{display}** → {role.mention} for {FD} **{price:,}** (ID: `{item_id}`)."
        )

    @commands.command(name="relicboost")
    @owner_only()
    async def relic_boost(self, ctx, price: int, hours: int, *, name: str):
        if price <= 0 or hours <= 0:
            return await ctx.send("✦ Price and hours must be positive.")
        shop    = self._load_shop(ctx.guild.id)
        item_id = str(shop.get("next_id", 1))
        shop["items"][item_id] = {"name": name, "price": price, "type": "boost", "hours": hours}
        shop["next_id"]        = int(item_id) + 1
        self._save_shop(ctx.guild.id, shop)
        await ctx.send(
            f"{YS} Added boost relic **{name}** ({BOOST_MULTIPLIER}× XP for {hours}h) for {FD} **{price:,}** (ID: `{item_id}`)."
        )

    @commands.command(name="relicremove")
    @owner_only()
    async def relic_remove(self, ctx, item_id: str):
        shop = self._load_shop(ctx.guild.id)
        if item_id not in shop.get("items", {}):
            return await ctx.send(f"✦ No relic with ID `{item_id}`.")
        name = shop["items"].pop(item_id)["name"]
        self._save_shop(ctx.guild.id, shop)
        await ctx.send(f"✦ **{name}** removed from the reliquary.")


async def setup(bot):
    await bot.add_cog(ReliquaryShop(bot))
