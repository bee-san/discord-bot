import asyncio
import logging
import os
import signal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord import app_commands

from uhb import bot as bot_module
from uhb import theme
from uhb.bot import (
    EXIT_CONFIG,
    UltimateHackingBot,
    describe_error,
    main,
    run,
)
from uhb.config import Config
from uhb.errors import UserError

COMMANDS = {
    "Decode with Ciphey",
    "What is this?",
    "binaries",
    "ciphey",
    "crack",
    "encode",
    "hash",
    "help",
    "identify",
    "jwt",
    "revshells",
    "tldr",
}
TOKEN = "fake.token.for-tests"


@pytest.fixture
async def bot(monkeypatch):
    """The bot with its commands loaded, but not connected."""
    bot = UltimateHackingBot(Config(token="secret"))
    monkeypatch.setattr(bot.tree, "sync", AsyncMock(return_value=[]))
    async with bot:
        await bot.setup_hook()
        yield bot


def interaction(done=False):
    fake = MagicMock(extras={})
    fake.command.qualified_name = "ciphey"
    fake.user.id = 123
    fake.guild.id = 456
    fake.response.is_done = lambda: done
    fake.response.send_message = AsyncMock()
    fake.edit_original_response = AsyncMock()
    fake.followup.send = AsyncMock()
    return fake


def invoke_error(original):
    command = SimpleNamespace(name="ciphey")
    return app_commands.CommandInvokeError(command, original)


async def test_all_commands_are_registered(bot):
    commands = bot.tree.get_commands()
    assert {command.name for command in commands} == COMMANDS
    for command in commands:
        payload = command.to_dict(bot.tree)
        # A person can install the bot too, and then it works everywhere.
        assert payload["integration_types"] == [0, 1]
        assert payload["contexts"] == [0, 1, 2]
        if isinstance(command, app_commands.ContextMenu):
            continue
        assert payload["description"] != "…"
        assert all(option["description"] != "…" for option in payload["options"])
    bot.tree.sync.assert_awaited_once_with(guild=None)


async def test_without_user_install_the_commands_are_for_servers(bot, caplog):
    config = {"scopes": [], "permissions": "0"}
    bot._application = MagicMock(user_integration_config=config)
    bot.check_installs()
    assert bot.tree.allowed_installs.user
    assert not caplog.records

    bot._application = MagicMock(user_integration_config=None)
    bot.check_installs()
    assert "User Install" in caplog.text
    for command in bot.tree.get_commands():
        assert command.to_dict(bot.tree)["integration_types"] == [0]


async def test_a_command_can_be_for_servers_only(bot):
    @bot.tree.command(description="Needs a server")
    @app_commands.allowed_contexts(guilds=True, dms=False, private_channels=False)
    @app_commands.allowed_installs(guilds=True, users=False)
    async def ban(interaction: discord.Interaction) -> None: ...

    payload = ban.to_dict(bot.tree)
    assert payload["integration_types"] == [0]
    assert payload["contexts"] == [0]


async def test_the_menus_go_with_their_cog(bot):
    await bot.reload_extension("cogs.cryptography")
    assert len(bot.tree.get_commands(type=discord.AppCommandType.message)) == 2
    await bot.unload_extension("cogs.cryptography")
    assert not bot.tree.get_commands(type=discord.AppCommandType.message)


async def test_the_intents_are_only_those_of_typed_commands(bot):
    assert {name for name, on in bot.intents if on} == {
        "guilds",
        "guild_messages",
        "dm_messages",
        "message_content",
    }


async def test_commands_can_be_synced_to_one_server(bot):
    bot.config = Config(token="secret", guild_id=42)
    await bot.sync_commands()
    guild = bot.tree.sync.await_args.kwargs["guild"]
    assert guild.id == 42
    assert {c.name for c in bot.tree.get_commands(guild=guild)} == COMMANDS


async def test_a_failed_sync_does_not_stop_the_bot(bot, caplog):
    response = MagicMock(status=500, reason="broken")
    bot.tree.sync.side_effect = discord.HTTPException(response, "no")
    await bot.sync_commands()
    assert "Could not sync" in caplog.text


async def test_a_command_answers(bot):
    fake = interaction()
    cog = bot.get_cog("Research")
    await cog.revshells.callback(cog, fake, "zsh")
    status = fake.response.send_message.await_args.kwargs
    assert "JACKING IN" in status["embed"].title
    assert status["ephemeral"] is False
    assert fake.edit_original_response.await_args.kwargs["embed"].title == "◈ zsh"


def test_a_user_error_is_shown_and_its_text_is_not_logged(caplog):
    caplog.set_level(logging.INFO)
    error = invoke_error(UserError("Not a hash."))
    assert describe_error(interaction(), error) == "Not a hash."
    assert "Not a hash." not in caplog.text
    assert "/ciphey by user 123 in guild 456" in caplog.text
    assert caplog.records[0].levelno == logging.INFO


def test_a_bug_is_logged_and_not_shown(caplog):
    message = describe_error(interaction(), invoke_error(ValueError("internal")))
    assert "internal" not in message
    reference = message.split("`")[1]
    assert reference in caplog.text
    assert "/ciphey by user 123 in guild 456" in caplog.text
    assert "ValueError: internal" in caplog.text
    assert caplog.records[0].levelno == logging.ERROR


def test_cooldown_message(caplog):
    caplog.set_level(logging.INFO)
    error = app_commands.CommandOnCooldown(app_commands.Cooldown(1, 30), 12.3)
    assert "12 s" in describe_error(interaction(), error)
    assert "on cooldown" in caplog.text


def test_missing_permissions_message():
    error = app_commands.MissingPermissions(["manage_guild"])
    message = describe_error(interaction(), error)
    assert "manage guild" in message
    assert "You need" in message


def test_bot_missing_permissions_message():
    error = app_commands.BotMissingPermissions(["send_messages"])
    message = describe_error(interaction(), error)
    assert "send messages" in message
    assert message.startswith("I need")


def test_bad_argument_message(caplog):
    caplog.set_level(logging.INFO)
    transformer = SimpleNamespace(_error_display_name="text")
    error = app_commands.TransformerError(
        "hunter2", discord.AppCommandOptionType.string, transformer
    )
    message = describe_error(interaction(), error)
    assert "isn't valid" in message
    assert "bad argument" in caplog.text
    assert "hunter2" not in caplog.text


def test_unknown_command_message():
    error = app_commands.CommandNotFound("nope", [])
    assert "Unknown command" in describe_error(interaction(), error)


def test_no_private_message():
    error = app_commands.NoPrivateMessage()
    assert "only works in a server" in describe_error(interaction(), error)


async def test_an_event_error_is_logged(bot, caplog):
    try:
        raise RuntimeError("listener broke")
    except RuntimeError:
        await bot.on_error("on_message")
    assert "on_message" in caplog.text
    assert "RuntimeError: listener broke" in caplog.text


@pytest.mark.parametrize("done", [False, True])
async def test_errors_are_answered_once(bot, done):
    fake = interaction(done)
    await bot.tree.on_error(fake, invoke_error(UserError("No.")))
    used, unused = fake.response.send_message, fake.edit_original_response
    if done:
        used, unused = unused, used
    used.assert_awaited_once()
    unused.assert_not_awaited()
    embed = used.await_args.kwargs["embed"]
    assert embed.description == f"No.\n{theme.WEBSITE_LINE}"


async def test_an_expired_interaction_is_ignored(bot):
    fake = interaction()
    response = MagicMock(status=404, reason="Not Found")
    fake.response.send_message.side_effect = discord.NotFound(response, "expired")
    await bot.tree.on_error(fake, invoke_error(UserError("No.")))


async def test_sigterm_closes_the_bot(monkeypatch):
    started = asyncio.Event()
    closed = []

    async def start(self, token):
        started.set()
        await asyncio.sleep(60)

    async def close(self):
        closed.append(True)

    monkeypatch.setattr(UltimateHackingBot, "start", start)
    monkeypatch.setattr(UltimateHackingBot, "close", close)
    task = asyncio.create_task(run(Config(token="secret")))
    await started.wait()
    os.kill(os.getpid(), signal.SIGTERM)
    async with asyncio.timeout(5):
        await task
    assert closed


@pytest.fixture
def quiet(monkeypatch):
    """main() without its changes to the root logger."""
    monkeypatch.setattr(bot_module, "setup_logging", lambda *_, **__: None)
    level = logging.getLogger().level
    yield
    logging.getLogger().setLevel(level)


async def test_the_http_client_uses_the_settings():
    bot = UltimateHackingBot(
        Config(token=TOKEN, http_timeout_seconds=2.0, http_max_bytes=123)
    )
    bot.tree.sync = AsyncMock(return_value=[])
    async with bot:
        await bot.setup_hook()
        assert bot.http_client._max_bytes == 123
        assert bot.http_client._session.timeout.total == 2.0


async def test_cooldowns_come_from_the_settings(bot):
    bot.config = Config(token=TOKEN, cooldown_seconds=7)
    await bot.reload_extension("cogs.cryptography")
    cog = bot.get_cog("Crypto")
    cog.decode = AsyncMock()
    fake = interaction()
    for _ in range(3):
        await cog.ciphey.callback(cog, fake, "x")
    with pytest.raises(app_commands.CommandOnCooldown) as caught:
        await cog.ciphey.callback(cog, fake, "x")
    assert caught.value.retry_after == pytest.approx(7, abs=0.5)
    assert cog.decode.await_count == 3

    somebody_else = interaction()
    somebody_else.user.id = 99
    await cog.ciphey.callback(cog, somebody_else, "x")


def test_main_without_a_token(monkeypatch, quiet, capsys):
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    assert main() == EXIT_CONFIG
    assert "ULTIMATE HACKING BOT" in capsys.readouterr().err


def test_main_with_a_wrong_token(monkeypatch, quiet, caplog):
    async def rejected(config):
        raise discord.LoginFailure("no")

    token = TOKEN
    monkeypatch.setenv("DISCORD_TOKEN", token)
    monkeypatch.setattr(bot_module, "run", rejected)
    assert main() == EXIT_CONFIG
    assert token not in caplog.text
