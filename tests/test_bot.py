import asyncio
import datetime
import logging
import os
import signal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord import app_commands

from uhb import bot as bot_module
from uhb.bot import (
    EXIT_CONFIG,
    UltimateHackingBot,
    describe_error,
    main,
    run,
)
from uhb.config import Config
from uhb.errors import UserError
from uhb.services import cracking
from uhb.services.ciphey import Decoded

COMMANDS = {"binaries", "ciphey", "crack", "help", "identify", "revshells", "tldr"}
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
        assert payload["description"] != "…"
        assert all(option["description"] != "…" for option in payload["options"])
    bot.tree.sync.assert_awaited_once_with(guild=None)


async def test_no_privileged_intents(bot):
    assert not bot.intents.message_content
    assert not bot.intents.members
    assert not bot.intents.presences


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


async def test_ciphey_answers_with_the_path(bot):
    cog = bot.get_cog("Crypto")
    cog.ciphey_runner.decode = AsyncMock(
        return_value=Decoded("hello", ("Base64", "Vigenere (key ```)"))
    )
    fake = interaction()
    await cog.ciphey.callback(cog, fake, "x")
    embed = fake.edit_original_response.await_args.kwargs["embed"]
    assert embed.description.startswith("```\nhello\n```")
    assert "Base64 → Vigenere" in embed.fields[0].value
    assert embed.fields[0].value.count("```") == 2


async def test_crack_names_its_source(bot, http):
    digest = "5f4dcc3b5aa765d61d8327deb882cf99"
    http.answers = {
        cracking.URL.format(hash=digest): '{"type":"md5","pass":"password"}'
    }
    bot.http_client, real = http, bot.http_client
    fake = interaction()
    cog = bot.get_cog("Crypto")
    await cog.crack.callback(cog, fake, digest)
    bot.http_client = real
    embed = fake.edit_original_response.await_args.kwargs["embed"]
    assert embed.title == "◈ Cracked MD5"
    assert "Source: [Weakpass](https://weakpass.com)" in embed.description


async def test_identify_answers(bot):
    fake = interaction()
    cog = bot.get_cog("Crypto")
    await cog.identify.callback(cog, fake, "5f4dcc3b5aa765d61d8327deb882cf99")
    assert "MD5" in fake.edit_original_response.await_args.kwargs["embed"].description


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
    assert used.await_args.kwargs["embed"].description == "No."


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
    command = bot.tree.get_command("ciphey")
    now = datetime.datetime.now(datetime.UTC)
    fake = SimpleNamespace(client=bot, user=SimpleNamespace(id=99), created_at=now)
    for _ in range(3):
        await command.checks[0](fake)
    with pytest.raises(app_commands.CommandOnCooldown) as caught:
        await command.checks[0](fake)
    assert caught.value.retry_after == pytest.approx(7, abs=0.1)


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
