"""Commands for encoded, encrypted and hashed text."""

from collections.abc import Callable

import discord
from discord import app_commands
from discord.ext import commands

from uhb.bot import UltimateHackingBot
from uhb.replies import code_block, result
from uhb.services import cracking, identify
from uhb.services.ciphey import Ciphey

Text = app_commands.Range[str, 1, 4000]


def _cooldown(uses: int) -> Callable[[discord.Interaction], app_commands.Cooldown]:
    """A per-user cooldown whose length comes from the settings."""

    def cooldown(interaction: discord.Interaction) -> app_commands.Cooldown:
        return app_commands.Cooldown(uses, interaction.client.config.cooldown_seconds)

    return cooldown


class Cryptography(commands.Cog):
    def __init__(self, bot: UltimateHackingBot) -> None:
        self.bot = bot
        self.hidden = bot.config.hidden_replies
        self.ciphey_runner = Ciphey(
            timeout=bot.config.ciphey_timeout_seconds,
            max_parallel=bot.config.ciphey_max_parallel,
        )

    @app_commands.command(description="Decode or decrypt text without knowing how")
    @app_commands.describe(text="The encoded or encrypted text")
    @app_commands.checks.dynamic_cooldown(_cooldown(3))
    async def ciphey(self, interaction: discord.Interaction, text: Text) -> None:
        await interaction.response.defer(ephemeral=self.hidden)
        answer = await self.ciphey_runner.decode(text)
        reply = result("Decoded", answer.plaintext, code=True)
        reply["embed"].add_field(name="Path", value=" → ".join(answer.path)[:1024])
        await interaction.followup.send(**reply)

    @app_commands.command(description="Look up the password behind a hash")
    @app_commands.describe(hash="An MD5, NTLM, SHA-1 or SHA-256 hash")
    @app_commands.checks.dynamic_cooldown(_cooldown(5))
    async def crack(
        self, interaction: discord.Interaction, hash: app_commands.Range[str, 1, 200]
    ) -> None:
        await interaction.response.defer(ephemeral=self.hidden)
        answer = await cracking.crack(self.bot.http_client, hash)
        reply = result(f"Cracked {answer.hash_type}", answer.plaintext, code=True)
        await interaction.followup.send(**reply)

    @app_commands.command(description="Find out what a hash or other text could be")
    @app_commands.describe(text="A hash, key, address, token, ID...")
    async def identify(self, interaction: discord.Interaction, text: Text) -> None:
        await interaction.response.defer(ephemeral=self.hidden)
        answer = await identify.identify(text)
        sections = []
        if answer.hashes:
            sections.append("**Hash types**\n" + code_block("\n".join(answer.hashes)))
        if answer.others:
            sections.append("**Formats**\n" + code_block("\n".join(answer.others)))
        await interaction.followup.send(**result("Identified", "\n".join(sections)))


async def setup(bot: UltimateHackingBot) -> None:
    await bot.add_cog(Cryptography(bot))
