"""Commands for encoded, encrypted and hashed text."""

from collections.abc import Callable

import discord
from discord import app_commands
from discord.ext import commands

from uhb import theme
from uhb.bot import UltimateHackingBot
from uhb.replies import finish, result, start
from uhb.services import cracking, identify
from uhb.services.ciphey import Ciphey

Text = app_commands.Range[str, 1, 4000]


def _cooldown(uses: int) -> Callable[[discord.Interaction], app_commands.Cooldown]:
    """A per-user cooldown whose length comes from the settings."""

    def cooldown(interaction: discord.Interaction) -> app_commands.Cooldown:
        return app_commands.Cooldown(uses, interaction.client.config.cooldown_seconds)

    return cooldown


# /help shows the name as the title of the category.
class Cryptography(commands.Cog, name="Crypto"):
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
        await start(
            interaction,
            theme.DECRYPTING,
            "Ciphey is looking for a way to read this text.",
            hidden=self.hidden,
        )
        answer = await self.ciphey_runner.decode(text)
        reply = result("Decoded", answer.plaintext, code=True)
        path = theme.code_block(" → ".join(answer.path), limit=theme.MAX_FIELD)
        reply["embed"].add_field(name="Path", value=path)
        await finish(interaction, reply, hidden=self.hidden)

    @app_commands.command(description="Look up the password behind a hash")
    @app_commands.describe(hash="An MD5, NTLM, SHA-1 or SHA-256 hash")
    @app_commands.checks.dynamic_cooldown(_cooldown(5))
    async def crack(
        self, interaction: discord.Interaction, hash: app_commands.Range[str, 1, 200]
    ) -> None:
        await start(
            interaction,
            theme.JACKING_IN,
            "Looking this hash up in the Weakpass database.",
            hidden=self.hidden,
        )
        answer = await cracking.crack(self.bot.http_client, hash)
        reply = result(
            f"Cracked {answer.hash_type}",
            answer.plaintext,
            code=True,
            source="[Weakpass](https://weakpass.com)",
        )
        await finish(interaction, reply, hidden=self.hidden)

    @app_commands.command(description="Find out what a hash or other text could be")
    @app_commands.describe(text="A hash, key, address, token, ID...")
    async def identify(self, interaction: discord.Interaction, text: Text) -> None:
        await start(
            interaction,
            theme.JACKING_IN,
            "Comparing this text with known hashes and formats.",
            hidden=self.hidden,
        )
        answer = await identify.identify(text)
        # Both limits together stay below that of the embed.
        sections = []
        if answer.hashes:
            hashes = theme.code_block("\n".join(answer.hashes), limit=1000)
            sections.append(f"**Hash types**\n{hashes}")
        if answer.others:
            others = theme.code_block("\n".join(answer.others), limit=2800)
            sections.append(f"**Formats**\n{others}")
        reply = result("Identified", "\n".join(sections))
        await finish(interaction, reply, hidden=self.hidden)


async def setup(bot: UltimateHackingBot) -> None:
    await bot.add_cog(Cryptography(bot))
