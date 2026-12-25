"""The bot itself: start, stop, command registration and error handling."""

import asyncio
import contextlib
import logging
import os
import signal
import sys
import traceback
import uuid

import discord
from discord import app_commands
from discord.ext import commands

from uhb import replies, theme
from uhb.config import Config, load_config
from uhb.errors import ConfigError, UserError
from uhb.http import HttpClient
from uhb.logging_config import setup_logging
from uhb.typed import TypedRequest

logger = logging.getLogger(__name__)

EXTENSIONS = ("cogs.cryptography", "cogs.help", "cogs.research")
ISSUES_URL = "https://github.com/bee-san/Ultimate-hacking-bot/issues"

# EX_CONFIG of sysexits.h. A restart can't fix a missing or wrong token, so a
# service manager can be told not to restart on this code.
EXIT_CONFIG = 78


def _interaction_context(interaction: discord.Interaction | TypedRequest) -> str:
    """Which command failed, for whom and where. Option values are left out."""
    command = interaction.command
    if isinstance(interaction, TypedRequest):
        what = interaction.name
    elif isinstance(command, app_commands.ContextMenu):
        what = f'the menu "{command.name}"'
    else:
        what = f"/{command.qualified_name}" if command else "a button"
    user = getattr(interaction.user, "id", "?")
    guild = getattr(interaction.guild, "id", None)
    where = f"guild {guild}" if guild is not None else "a direct message"
    return f"{what} by user {user} in {where}"


def _permissions(permissions: list[str]) -> str:
    names = [permission.replace("_", " ") for permission in permissions]
    return ", ".join(names) if names else "required"


def _unexpected(error: Exception, where: str, *, typed: bool = False) -> str:
    """Log an unexpected error with a reference and return the user's message.

    The text of an exception can repeat what a person wrote. The bot promises not
    to log messages, so for a typed command that text stays out.
    """
    reference = uuid.uuid4().hex[:8]
    if typed:
        trace = "".join(traceback.format_tb(error.__traceback__))
        kind = type(error).__name__
        logger.error("%s failed (reference %s): %s\n%s", where, reference, kind, trace)
    else:
        logger.error("%s failed (reference %s)", where, reference, exc_info=error)
    return (
        "Something went wrong in the bot. Try again. If it keeps happening, "
        f"[report it]({ISSUES_URL}) with the reference `{reference}`."
    )


class CommandTree(app_commands.CommandTree):
    """Answers every failed command with an embed."""

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
        /,
    ) -> None:
        await answer_error(interaction, error)


async def answer_error(
    interaction: discord.Interaction | TypedRequest, error: Exception
) -> None:
    """Tell the person what went wrong with their command or button."""
    message = describe_error(interaction, error)
    where = _interaction_context(interaction)
    try:
        # The interaction may have expired, then nobody can be told.
        await replies.fail(interaction, message)
    except discord.HTTPException:
        logger.debug("%s: could not send the error message", where, exc_info=True)


def describe_error(
    interaction: discord.Interaction | TypedRequest, error: Exception
) -> str:
    """Turn an error into a message for the user, and log it with context.

    What the person typed is never logged, because people paste secrets. The text
    of a UserError can repeat it, so that stays out too.
    """
    cause = getattr(error, "original", error)
    where = _interaction_context(interaction)

    if isinstance(cause, UserError):
        logger.info("%s: answered with an explanation", where)
        return str(cause)
    if isinstance(error, app_commands.CommandOnCooldown):
        logger.info("%s: on cooldown for %.1f s", where, error.retry_after)
        return f"Slow down. Try again in {error.retry_after:.0f} s."
    if isinstance(error, app_commands.MissingPermissions):
        logger.info("%s: missing permissions %s", where, error.missing_permissions)
        return (
            f"You need the {_permissions(error.missing_permissions)} permission "
            "to use this command. A server admin can give it to you."
        )
    if isinstance(error, app_commands.BotMissingPermissions):
        logger.warning(
            "%s: bot is missing permissions %s", where, error.missing_permissions
        )
        return (
            f"I need the {_permissions(error.missing_permissions)} permission "
            "to do that. A server admin can give it to me."
        )
    if isinstance(error, app_commands.NoPrivateMessage):
        logger.info("%s: used in a direct message", where)
        return "This command only works in a server. Use it there."
    if isinstance(error, app_commands.TransformerError):
        logger.info("%s: bad argument", where)
        return (
            "That value isn't valid for this command. Check the options and try again."
        )
    if isinstance(error, app_commands.CheckFailure):
        logger.info("%s: check failed: %s", where, error)
        return "You can't use this command here. Try another channel."
    if isinstance(error, app_commands.CommandNotFound):
        logger.info("%s: unknown command", where)
        return "Unknown command. Try again in a moment."
    if isinstance(error, app_commands.CommandSignatureMismatch):
        logger.info("%s: command signature changed", where)
        return "This command has changed. Restart Discord and try again."

    return _unexpected(cause, where, typed=isinstance(interaction, TypedRequest))


class UltimateHackingBot(commands.Bot):
    http_client: HttpClient

    def __init__(self, config: Config, *, messages: bool = True) -> None:
        # "guilds" only fills the server cache. The other three are for the commands
        # that people type (uhb/typed.py). message_content is a privileged intent.
        super().__init__(
            command_prefix=commands.when_mentioned,
            help_command=None,
            description=config.description,
            intents=discord.Intents(
                guilds=True,
                guild_messages=messages,
                dm_messages=messages,
                message_content=messages,
            ),
            # Don't keep the messages of other people in memory.
            max_messages=None,
            allowed_mentions=discord.AllowedMentions.none(),
            tree_cls=CommandTree,
            # Every command works wherever a person or a server has installed the
            # bot. One that needs a server has to rule out the other two contexts:
            # @app_commands.guild_only() alone doesn't change these defaults.
            allowed_installs=app_commands.AppInstallationType(guild=True, user=True),
            allowed_contexts=app_commands.AppCommandContext(
                guild=True, dm_channel=True, private_channel=True
            ),
        )
        self.config = config

    async def setup_hook(self) -> None:
        self.http_client = HttpClient(
            timeout=self.config.http_timeout_seconds,
            max_bytes=self.config.http_max_bytes,
        )
        for extension in EXTENSIONS:
            await self.load_extension(extension)
        self.check_installs()
        await self.sync_commands()

    def check_installs(self) -> None:
        """Offer the commands to people only if the app can be installed by them.

        Discord takes an install type for a command only if the app has it too.
        """
        if self.application and self.application.user_integration_config is None:
            logger.warning(
                "The commands only work in servers that have installed the bot. To "
                "let people install it too, turn on Installation > User Install in "
                "the Discord developer portal and restart the bot"
            )
            self.tree.allowed_installs = app_commands.AppInstallationType(guild=True)

    async def sync_commands(self) -> None:
        """Tell Discord which commands exist.

        With a guild ID they are registered in that server only, for development.
        """
        guild = None
        if self.config.guild_id is not None:
            guild = discord.Object(self.config.guild_id)
            self.tree.copy_global_to(guild=guild)
        try:
            synced = await self.tree.sync(guild=guild)
        except discord.HTTPException:
            # The commands of the last sync still work.
            logger.exception("Could not sync the commands")
        else:
            where = "everywhere" if guild is None else f"in server {guild.id}"
            logger.info("Synced %d commands %s", len(synced), where)

    async def on_ready(self) -> None:
        # Runs again after a reconnect, so it only logs.
        logger.info(
            "Running as %s (ID: %s) in %d servers",
            self.user,
            self.user.id if self.user else "?",
            len(self.guilds),
        )

    async def on_message(self, message: discord.Message, /) -> None:
        """Leave messages to the cogs that listen for them.

        discord.py would look for a command of its own in each one that mentions
        the bot, and write the word it doesn't know to the log.
        """

    async def on_error(self, event_method: str, /, *args, **kwargs) -> None:
        """Log an exception in an event listener instead of only stderr."""
        logger.exception("Error in the %s event handler", event_method)

    async def close(self) -> None:
        await super().close()
        if hasattr(self, "http_client"):
            await self.http_client.close()


async def connect(config: Config) -> None:
    """Run the bot. Without the Message Content intent, only typed commands are off."""
    try:
        async with UltimateHackingBot(config) as bot:
            await bot.start(config.token)
    except discord.PrivilegedIntentsRequired:
        logger.warning(
            "Discord refused the Message Content intent, so $ciphey, $ares and $what "
            "are off. Everything else works. To have them, turn on Bot > Message "
            "Content Intent in the Discord developer portal and restart the bot"
        )
        async with UltimateHackingBot(config, messages=False) as bot:
            await bot.start(config.token)


async def run(config: Config) -> None:
    """Run the bot until it is told to stop with SIGINT or SIGTERM."""
    task = asyncio.current_task()
    stopping = False

    def stop() -> None:
        nonlocal stopping
        # A second signal must not interrupt the shutdown.
        if not stopping:
            stopping = True
            logger.info("Shutting down")
            if task is not None:
                task.cancel()

    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        # Windows has no signal handlers in asyncio. Ctrl+C still works there.
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(signum, stop)

    try:
        await connect(config)
    except asyncio.CancelledError:
        if not stopping:
            raise


def main() -> int:
    """Return the exit code of the process."""
    # The bot doesn't use voice, so its missing libraries are not worth a warning.
    discord.VoiceClient.warn_nacl = False
    discord.VoiceClient.warn_dave = False
    colour = sys.stderr.isatty() and "NO_COLOR" not in os.environ
    print(theme.banner(colour=colour), file=sys.stderr)
    try:
        config = load_config()
        setup_logging(
            config.log_level,
            log_file=config.log_file,
            max_bytes=config.log_max_bytes,
            backup_count=config.log_backup_count,
        )
        asyncio.run(run(config))
    except ConfigError as error:
        logger.critical("%s", error)
        return EXIT_CONFIG
    except discord.LoginFailure:
        logger.critical("Discord rejected DISCORD_TOKEN")
        return EXIT_CONFIG
    except KeyboardInterrupt:
        pass
    except Exception:
        logger.exception("The bot stopped unexpectedly")
        return 1
    return 0
