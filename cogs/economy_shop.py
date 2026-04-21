import discord
from discord.ext import commands
from collections import Counter
from typing import Optional
import time

import db as database
from enums import ItemType
from .economy_utils import (
    MODULE, BOOST_MULTIPLIER,
    FD, RB, WB, WC, CD, YS, WS,
    owner_only, parse_amount,
)


class ReliquaryShop(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="relics")
    async def relics(self, ctx):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        items = await database.get_shop_items(self.bot.db, ctx.guild.id)
        if not items:
            return await ctx.send(f"{WC} The reliquary is empty. The keeper may add relics.")
        embed = discord.Embed(
            title=f"{RB} Relic Exchange {WB}",
            color=discord.Color.from_rgb(208, 208, 208),
        )
        type_icons = {ItemType.ITEM: WC, ItemType.ROLE: WB, ItemType.BOOST: YS}
        for item in items:
            icon = type_icons.get(item["type"], WC)
            sub  = ""
            if item["type"] == ItemType.ROLE:
                role = ctx.guild.get_role(item["role_id"] or 0)
                sub  = f"\nGrants: {role.mention if role else '`Unknown Role`'}"
            elif item["type"] == ItemType.BOOST:
                sub = f"\nEffect: **{BOOST_MULTIPLIER}× XP** for **{item['boost_hours']}h**"
            embed.add_field(
                name=f"{icon} {item['name']}",
                value=f"Cost: {FD} **{item['price']:,} Embers**\n`ID: {item['id']}`{sub}",
                inline=False,
            )
        embed.set_footer(text="Use !bind <id> to bind a relic. The echo awaits your choice.")
        await ctx.send(embed=embed)

    @commands.command(name="bind")
    async def bind(self, ctx, item_id: str):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        try:
            iid = int(item_id)
        except ValueError:
            return await ctx.send(f"✦ No relic with ID `{item_id}`. Check `!relics`.")
        item = await database.get_shop_item(self.bot.db, ctx.guild.id, iid)
        if not item:
            return await ctx.send(f"✦ No relic with ID `{item_id}`. Check `!relics`.")

        user = await database.get_user(self.bot.db, ctx.guild.id, ctx.author.id)
        if user.get("balance", 0) < item["price"]:
            return await ctx.send(
                f"✦ Not enough Embers. Need **{item['price']:,}**, you hold **{user['balance']:,}**."
            )
        user["balance"] -= item["price"]

        if item["type"] == ItemType.ROLE:
            role = ctx.guild.get_role(item["role_id"] or 0)
            if role is None:
                return await ctx.send("✦ The bound role no longer exists. Speak to the keeper.")
            try:
                await ctx.author.add_roles(role, reason="Relic purchase")
            except discord.Forbidden:
                return await ctx.send("✦ The echo lacks permission to grant this vessel.")
            await database.save_user(self.bot.db, user)
            await database.add_inventory_item(self.bot.db, ctx.guild.id, ctx.author.id, item["name"], shop_item_id=item["id"])
            await ctx.send(f"{WB} **{item['name']}** bound. The vessel {role.mention} is now yours. {FD}")

        elif item["type"] == ItemType.BOOST:
            hours         = item["boost_hours"] or 24
            now           = time.time()
            current_until = user.get("boost_until", 0)
            user["boost_until"] = max(current_until, now) + hours * 3600
            await database.save_user(self.bot.db, user)
            await database.add_inventory_item(self.bot.db, ctx.guild.id, ctx.author.id, item["name"], shop_item_id=item["id"])
            await ctx.send(
                f"{YS} **{item['name']}** activated. Your essence flows at **{BOOST_MULTIPLIER}×** for **{hours}h**. {WS}"
            )

        else:
            await database.save_user(self.bot.db, user)
            await database.add_inventory_item(self.bot.db, ctx.guild.id, ctx.author.id, item["name"], shop_item_id=item["id"])
            await ctx.send(f"{WC} **{item['name']}** has been bound to you for {FD} **{item['price']:,} Embers**. {RB}")

    @commands.command(name="reliquary")
    async def reliquary(self, ctx, member: Optional[discord.Member] = None):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        target = member or ctx.author
        inv    = await database.get_inventory(self.bot.db, ctx.guild.id, target.id)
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
        item_id = await database.add_shop_item(self.bot.db, ctx.guild.id, name, amount)
        await ctx.send(f"{WC} Added **{name}** to the reliquary for {FD} **{amount:,}** (ID: `{item_id}`).")

    @commands.command(name="relicrole")
    @owner_only()
    async def relic_role(self, ctx, role: discord.Role, price: int, *, name: str = ""):
        if price <= 0:
            return await ctx.send("✦ Price must be positive.")
        display = name or role.name
        item_id = await database.add_shop_item(
            self.bot.db, ctx.guild.id, display, price, type_=ItemType.ROLE, role_id=role.id
        )
        await ctx.send(
            f"{WB} Added role relic **{display}** → {role.mention} for {FD} **{price:,}** (ID: `{item_id}`)."
        )

    @commands.command(name="relicboost")
    @owner_only()
    async def relic_boost(self, ctx, price: int, hours: int, *, name: str):
        if price <= 0 or hours <= 0:
            return await ctx.send("✦ Price and hours must be positive.")
        item_id = await database.add_shop_item(
            self.bot.db, ctx.guild.id, name, price, type_=ItemType.BOOST, boost_hours=hours
        )
        await ctx.send(
            f"{YS} Added boost relic **{name}** ({BOOST_MULTIPLIER}× XP for {hours}h) for {FD} **{price:,}** (ID: `{item_id}`)."
        )

    @commands.command(name="relicremove")
    @owner_only()
    async def relic_remove(self, ctx, item_id: str):
        try:
            iid = int(item_id)
        except ValueError:
            return await ctx.send(f"✦ No relic with ID `{item_id}`.")
        item = await database.get_shop_item(self.bot.db, ctx.guild.id, iid)
        if not item:
            return await ctx.send(f"✦ No relic with ID `{item_id}`.")
        await database.remove_shop_item(self.bot.db, ctx.guild.id, iid)
        await ctx.send(f"✦ **{item['name']}** removed from the reliquary.")


async def setup(bot):
    await bot.add_cog(ReliquaryShop(bot))
