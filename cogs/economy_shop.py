import discord
from discord.ext import commands
import asyncio
from collections import Counter
from typing import Optional
import time
import logging
from pathlib import Path

from . import familiars

import db as database
from enums import ItemType
from .economy_utils import (
    MODULE, BOOST_MULTIPLIER,
    FD, RB, WB, WC, CD, YS, WS,
    admin_only, parse_amount,
)


logger = logging.getLogger(__name__)

ART = Path(__file__).resolve().parents[1] / "assets" / "reliquary"
RARITY_COLORS = {"Common": 0xA7BB97, "Uncommon": 0xE0A973, "Rare": 0x99B8EA, "Legendary": 0xC5A2F3}


async def send_card(send, embed, *, art=None, full_image=False, **kwargs):
    if art:
        try:
            file = discord.File(ART / f"{art}.jpg")
        except OSError:
            file = None
        if file:
            illustrated = embed.copy()
            url = f"attachment://{file.filename}"
            if full_image:
                illustrated.set_image(url=url)
            else:
                illustrated.set_thumbnail(url=url)
            try:
                return await send(embed=illustrated, file=file, **kwargs)
            except discord.Forbidden as error:
                if error.code != 50013:  # Missing Permissions
                    raise
            finally:
                file.close()
    try:
        return await send(embed=embed, **kwargs)
    except discord.Forbidden as error:
        if error.code != 50013:
            raise
    # An embed permission failure should still leave the command usable in text.
    lines = [embed.title, embed.description, *(f"{field.name}\n{field.value}" for field in embed.fields),
             embed.footer.text]
    return await send("\n\n".join(line for line in lines if line)[:2000], **kwargs)


def detail(key):
    item = familiars.SHOP.get(key) or familiars.PETS[key]
    embed = discord.Embed(title=f"{WC} {item.name}", color=RARITY_COLORS[item.rarity],
                          description=f"**{item.rarity}**\n{item.effect}")
    if key in familiars.SHOP:
        embed.add_field(name=f"{FD} {item.price:,} Embers", value=f"`!bind {key}`", inline=False)
    if key in familiars.EGGS:
        embed.add_field(name=f"{WB} Hatch odds", value=familiars.hatch_odds(key), inline=False)
        embed.set_footer(text=f"Open with !hatch {key}. Your first familiar equips automatically.")
    elif key in familiars.PETS:
        embed.set_footer(text=f"Equip with !pet {key}. One familiar gives its bonus at a time.")
    else:
        embed.set_footer(text="Charges activate automatically and carry over between sessions.")
    return embed


def shop_error(reference):
    return f"{WC} Echo couldn’t complete that shop request. Reference: `{reference}`."


def catalogue_pages(guild, relics):
    def stock_row(key):
        item = familiars.SHOP[key]
        return (
            item.name,
            f"{item.effect}\n{FD} **{item.price:,} Embers** · {item.rarity} · `!bind {key}`",
            key,
        )

    pages = [
        ("Power-ups", [stock_row(key) for key in familiars.SHOP if key not in familiars.EGGS]),
        ("Familiar eggs", [stock_row(key) for key in familiars.EGGS]),
    ]
    server_rows = []
    for item in relics:
        effect = "Collectible relic."
        if item["type"] == ItemType.ROLE:
            role = guild.get_role(item["role_id"] or 0)
            effect = f"Grants {role.mention}." if role else "The granted role is unavailable."
        elif item["type"] == ItemType.BOOST:
            effect = f"Multiplies XP by {BOOST_MULTIPLIER} for {item['boost_hours']} hours."
        server_rows.append((
            discord.utils.escape_markdown(item["name"][:200]),
            f"{effect}\n{FD} **{item['price']:,} Embers** · `!bind {item['id']}`",
            None,
        ))
    pages.extend(("Server relics", server_rows[start:start + 3]) for start in range(0, len(server_rows), 3))
    return pages


class Catalogue(discord.ui.LayoutView):
    def __init__(self, owner, pages):
        super().__init__(timeout=180)
        self.owner = owner
        self.pages = pages
        self.page = 0
        self.with_art = True
        self.lock = asyncio.Lock()

    def render(self):
        self.clear_items()
        heading, rows = self.pages[self.page]
        container = discord.ui.Container(
            discord.ui.TextDisplay(f"## {RB} The Reliquary {WB}\n**{heading}**"),
            accent_color=0xB83E58,
        )
        files = []
        for name, info, art in rows:
            container.add_item(discord.ui.Separator())
            text = discord.ui.TextDisplay(f"### {name}\n{info}")
            file = None
            if self.with_art and art:
                try:
                    file = discord.File(ART / f"{art}.jpg")
                except OSError:
                    logger.warning("Reliquary artwork is unavailable for %s", art)
            if file:
                files.append(file)
                thumbnail = discord.ui.Thumbnail(f"attachment://{file.filename}", description=name)
                container.add_item(discord.ui.Section(text, accessory=thumbnail))
            else:
                container.add_item(text)

        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(
            f"-# Page {self.page + 1}/{len(self.pages)} · Use !shop <key> for details or hatch odds."
        ))
        controls = discord.ui.ActionRow()
        for label, emoji, step in (("Previous", "◀️", -1), ("Next", "▶️", 1)):
            button = discord.ui.Button(
                label=label, emoji=emoji, style=discord.ButtonStyle.secondary,
                disabled=not 0 <= self.page + step < len(self.pages),
            )

            async def navigate(interaction, offset=step):
                if interaction.user.id != self.owner:
                    return await interaction.response.send_message("Open your own catalogue with `!shop`.", ephemeral=True)
                async with self.lock:
                    target = self.page + offset
                    if not 0 <= target < len(self.pages):
                        return await interaction.response.defer()
                    previous = self.page
                    self.page = target
                    try:
                        await self.deliver(interaction.response.edit_message, "attachments")
                    except Exception:
                        self.page = previous
                        raise

            button.callback = navigate
            controls.add_item(button)
        container.add_item(controls)
        self.add_item(container)
        return files

    async def deliver(self, send, file_arg="files"):
        files = self.render()
        try:
            return await send(view=self, **{file_arg: files})
        except discord.Forbidden as error:
            if not files or error.code != 50013:
                raise
        finally:
            for file in files:
                file.close()
        self.with_art = False
        self.render()
        return await send(view=self, **{file_arg: []})

    async def on_error(self, interaction, error, item):
        logger.error("Reliquary menu failed ref=%s", interaction.id, exc_info=error)
        send = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
        try:
            await send(shop_error(interaction.id), ephemeral=True)
        except discord.HTTPException:
            logger.warning("Could not deliver Reliquary menu error ref=%s", interaction.id)


class ReliquaryShop(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="relics", aliases=["shop"])
    async def relics(self, ctx, key: str = ""):
        """Browse charms, eggs, familiars and server relics."""
        print(f"[reliquary] browse ref={ctx.message.id} guild={ctx.guild.id} channel={ctx.channel.id}", flush=True)
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return await ctx.send(f"{WC} The Reliquary is closed while the economy module is disabled. An Echo admin can enable it with `!conduit`.")
        if key:
            key = key.lower()
            if key in familiars.SHOP or key in familiars.PETS:
                return await send_card(ctx.send, detail(key), art=key)
            return await ctx.send(f"{WC} Browse `!shop` for the item keys.")
        relics = await database.get_shop_items(self.bot.db, ctx.guild.id)
        catalogue = Catalogue(ctx.author.id, catalogue_pages(ctx.guild, relics))
        await catalogue.deliver(ctx.send)

    @relics.error
    async def relics_error(self, ctx, error):
        if not isinstance(error, commands.CommandInvokeError):
            return
        ctx.reliquary_error_reported = True
        reference = ctx.message.id
        logger.error("Reliquary browse failed ref=%s", reference, exc_info=error.original)
        try:
            await ctx.send(shop_error(reference))
        except discord.HTTPException:
            logger.warning("Could not deliver Reliquary error ref=%s", reference)

    @commands.command(name="bind")
    async def bind(self, ctx, item_id: str):
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        key = item_id.lower()
        if key in familiars.SHOP:
            item = familiars.SHOP[key]
            try:
                await familiars.purchase((ctx.guild.id, ctx.author.id), key)
            except ValueError as error:
                return await ctx.send(f"{WC} {error}")
            use = f"Use `!hatch {key}` to meet your familiar." if key in familiars.EGGS else item.effect
            embed = discord.Embed(title=f"{YS} {item.name} bound", color=RARITY_COLORS[item.rarity],
                                  description=f"{FD} **{item.price:,} Embers** spent.\n\n{use}")
            return await send_card(ctx.send, embed, art=key)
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
        stock = await familiars.inventory(self.bot.db, (ctx.guild.id, target.id))
        if not inv and not stock:
            return await ctx.send(f"✦ **{target.display_name}**'s reliquary is empty.")
        counts = Counter(inv)
        lines  = [f"{WC} `×{c}` {n}" for n, c in counts.items()]
        for key, quantity, equipped in stock:
            if key in familiars.SHOP:
                unit = "eggs" if key in familiars.EGGS else "charges"
                lines.append(f"{YS} **{familiars.SHOP[key].name}** · {quantity} {unit}")
            elif key in familiars.PETS:
                lines.append(f"{WB} **{familiars.PETS[key].name}** ×{quantity}" + (" · Equipped" if equipped else ""))
        embed  = discord.Embed(
            title=f"{RB} Relics of {target.display_name} {WB}",
            description="\n".join(lines),
            color=discord.Color.from_rgb(208, 208, 208),
        )
        embed.set_footer(text="Echo remembers what you carry.")
        await ctx.send(embed=embed)

    @commands.command()
    async def hatch(self, ctx, egg: str):
        """Hatch a moss or astral egg from your reliquary."""
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        key = egg.lower()
        if key not in familiars.EGGS:
            return await ctx.send("Choose `!hatch moss` or `!hatch astral`.")
        try:
            pet_key, equipped = await familiars.hatch((ctx.guild.id, ctx.author.id), key)
        except ValueError as error:
            return await ctx.send(f"{WC} {error}")
        pet = familiars.PETS[pet_key]
        embed = discord.Embed(title=f"{WB} {pet.name} hatched!", color=RARITY_COLORS[pet.rarity],
                              description=f"**{pet.rarity} familiar**\n{pet.effect}")
        embed.set_footer(text="Your first familiar is equipped." if equipped else f"Equip with !pet {pet_key}.")
        await send_card(ctx.send, embed, art=pet_key, full_image=True)

    @commands.command(name="pets", aliases=["pet"])
    async def pets(self, ctx, key: str = ""):
        """View your familiars or equip one by key."""
        if not await database.is_module_enabled(self.bot.db, ctx.guild.id, MODULE):
            return
        owner = (ctx.guild.id, ctx.author.id)
        if key:
            key = key.lower()
            if key not in familiars.PETS:
                return await ctx.send("Use `!pets` to see the keys for your familiars.")
            try:
                await familiars.equip(owner, key)
            except ValueError as error:
                return await ctx.send(f"{WC} {error}")
            pet = familiars.PETS[key]
            embed = discord.Embed(title=f"{WB} {pet.name} equipped", description=pet.effect,
                                  color=RARITY_COLORS[pet.rarity])
            return await send_card(ctx.send, embed, art=key)
        embed = discord.Embed(title=f"{WB} Your Familiars", color=0xD0D0D0)
        active = None
        for key, count, equipped in await familiars.inventory(self.bot.db, owner):
            if key in familiars.PETS:
                pet = familiars.PETS[key]
                equip_text = "Equipped" if equipped else f"`!pet {key}`"
                embed.add_field(name=f"{pet.name} ×{count} · {pet.rarity}",
                                value=f"{pet.effect}\n{equip_text}", inline=False)
                if equipped:
                    active = key
        if active:
            return await send_card(ctx.send, embed, art=active)
        if not embed.fields:
            embed.description = "Your first familiar is waiting inside an egg. Browse `!shop`."
        await ctx.send(embed=embed)

    @commands.command(name="relicadd")
    @admin_only()
    async def relic_add(self, ctx, price: str, *, name: str):
        amount, err = parse_amount(price)
        if err:
            return await ctx.send(err)
        if amount <= 0:
            return await ctx.send("✦ Price must be positive.")
        item_id = await database.add_shop_item(self.bot.db, ctx.guild.id, name, amount)
        await ctx.send(f"{WC} Added **{name}** to the reliquary for {FD} **{amount:,}** (ID: `{item_id}`).")

    @commands.command(name="relicrole")
    @admin_only()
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
    @admin_only()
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
    @admin_only()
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
