"""
enums.py — shared string enumerations for the Echos data layer.

Using StrEnum so enum members compare equal to their
string values and can be passed directly to SQLite without conversion.
"""

from enum import StrEnum


class Cooldown(StrEnum):
    """Actions that have per-user cooldown timestamps."""
    DAILY = "daily"
    WORK  = "work"
    ROB   = "rob"
    HEIST = "heist"
    HEIST_PAYOUT = "heist-payout"


class ItemType(StrEnum):
    """Shop item types stored in the shop_items table."""
    ITEM  = "item"
    ROLE  = "role"
    BOOST = "boost"


class GranteeType(StrEnum):
    """Who a permission is granted to."""
    USER = "user"
    ROLE = "role"


class Permission(StrEnum):
    """Named permissions used by the permission system."""
    USE_BOT = "use_bot"
