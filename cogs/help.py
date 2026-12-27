"""/help: the list of everything the bot can do."""

import discord
from discord import app_commands
from discord.ext import commands

from uhb import theme
from uhb.bot import UltimateHackingBot
from uhb.replies import respond
from uhb.typed import HELP

MENUS = {
    discord.AppCommandType.message: "a message",
    discord.AppCommandType.user: "a person",
}


def _describe(command: app_commands.Command | app_commands.ContextMenu) -> str:
    if isinstance(command, app_commands.ContextMenu):
        return f"`{command.name}`: right-click or long-press {MENUS[command.type]} and open Apps"
    usage = [command.qualified_name]
    usage += [option.display_name for option in command.parameters if option.required]
    return f"`/{' '.join(usage)}`: {command.description}"


def command_list(bot: UltimateHackingBot) -> str:
    """Everything in the command tree, grouped by the name of its cog."""
    titles = {cog.__module__: name for name, cog in bot.cogs.items()}
    entries: list[app_commands.Command | app_commands.ContextMenu] = [
        command
        for command in bot.tree.walk_commands()
        if isinstance(command, app_commands.Command)
    ]
    for menu_type in MENUS:
        entries += bot.tree.get_commands(type=menu_type)

    categories: dict[str, list[str]] = {}
    for entry in entries:
        # Whoever reads the list has found /help already.
        if entry.module != __name__:
            title = titles.get(entry.module or "", "Other")
            categories.setdefault(title, []).append(_describe(entry))
    sections = [
        "\n".join([f"**{title}**", *sorted(categories[title])])
        for title in sorted(categories)
    ]
    if bot.intents.message_content:
        sections.append(HELP)
    return "\n\n".join(sections)


class Help(commands.Cog):
    def __init__(self, bot: UltimateHackingBot) -> None:
        self.bot = bot

    @app_commands.command(description="Show what this bot can do")
    async def help(self, interaction: discord.Interaction) -> None:
        await respond(
            interaction,
            {"embed": theme.info("Commands", command_list(self.bot))},
            hidden=self.bot.config.hidden_replies,
        )


async def setup(bot: UltimateHackingBot) -> None:
    await bot.add_cog(Help(bot))
