"""Commands that look something up."""

import discord
from discord import app_commands
from discord.ext import commands

from uhb import theme
from uhb.bot import UltimateHackingBot
from uhb.replies import finish, result, start
from uhb.services import revshells, tldr
from uhb.services.binaries import Binaries

Name = app_commands.Range[str, 1, 100]


class Research(commands.Cog):
    def __init__(self, bot: UltimateHackingBot) -> None:
        self.bot = bot
        self.hidden = bot.config.hidden_replies
        self.binaries_lists = Binaries(bot.http_client)

    @app_commands.command(description="Ways to abuse a binary (GTFOBins and LOLBAS)")
    @app_commands.describe(name="For example vim or certutil")
    async def binaries(self, interaction: discord.Interaction, name: Name) -> None:
        await start(
            interaction,
            theme.JACKING_IN,
            "Looking this binary up in GTFOBins and LOLBAS.",
            hidden=self.hidden,
        )
        replies = [
            result(
                binary.name,
                binary.text,
                code=True,
                url=binary.url,
                source=binary.source,
                filename=f"{binary.name}.txt",
            )
            for binary in await self.binaries_lists.find(name)
        ]
        await finish(interaction, *replies, hidden=self.hidden)

    @app_commands.command(description="Short examples for a command line tool")
    @app_commands.describe(command="For example tar or git commit")
    async def tldr(self, interaction: discord.Interaction, command: Name) -> None:
        await start(
            interaction,
            theme.JACKING_IN,
            "Looking this command up in tldr-pages.",
            hidden=self.hidden,
        )
        page = await tldr.find_page(self.bot.http_client, command)
        reply = result(page.title, page.text, url=page.url, source="tldr-pages")
        await finish(interaction, reply, hidden=self.hidden)

    @app_commands.command(description="Find a reverse shell")
    @app_commands.describe(name="For example bash, python or powershell")
    async def revshells(self, interaction: discord.Interaction, name: Name) -> None:
        await start(
            interaction,
            theme.JACKING_IN,
            "Looking for reverse shells with this name.",
            hidden=self.hidden,
        )
        replies = [
            result(shell, command, code=True, filename="shell.txt")
            for shell, command in revshells.find_shells(name)
        ]
        await finish(interaction, *replies, hidden=self.hidden)


async def setup(bot: UltimateHackingBot) -> None:
    await bot.add_cog(Research(bot))
