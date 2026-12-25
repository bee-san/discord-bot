"""A limit on how often one person can use something."""

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

if TYPE_CHECKING:
    from uhb.typed import TypedRequest


class Cooldown:
    """Shared by everything that starts the same work: commands, buttons and menus."""

    def __init__(self, uses: int, seconds: float) -> None:
        self._people = commands.CooldownMapping.from_cooldown(
            uses, seconds, lambda interaction: interaction.user.id
        )

    def use(self, interaction: "discord.Interaction | TypedRequest") -> None:
        """Count one use, or raise CommandOnCooldown if there were too many."""
        if retry_after := self._people.update_rate_limit(interaction):
            bucket = self._people.get_bucket(interaction)
            raise app_commands.CommandOnCooldown(bucket, retry_after)
