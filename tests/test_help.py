from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from conftest import check_reply
from discord import app_commands

from uhb import theme
from uhb.bot import UltimateHackingBot
from uhb.config import Config


@pytest.fixture
async def bot(monkeypatch):
    bot = UltimateHackingBot(Config(token="secret"))
    monkeypatch.setattr(bot.tree, "sync", AsyncMock(return_value=[]))
    async with bot:
        await bot.setup_hook()
        yield bot


async def help_embed(bot):
    fake = MagicMock()
    fake.response.send_message = AsyncMock()
    cog = bot.get_cog("Help")
    await cog.help.callback(cog, fake)
    reply = fake.response.send_message.await_args.kwargs
    check_reply(reply)
    return reply["embed"]


async def test_help_lists_the_commands_by_category(bot):
    embed = await help_embed(bot)
    crypto, research, typed = embed.description.split("\n\n")
    assert crypto.splitlines() == [
        "**Crypto**",
        "`/ciphey text`: Decode or decrypt text without knowing how",
        "`/crack hash`: Look up the password behind a hash",
        "`/encode format text`: Write text in Base64, hex, ROT13 or Morse code",
        "`/hash text`: Hash text with MD5, SHA-1, SHA-256 and SHA-512",
        "`/identify text`: Find out what a hash or other text could be",
        "`/jwt token`: Read a JSON Web Token without its key",
        "`Decode with Ciphey`: right-click or long-press a message and open Apps",
        "`What is this?`: right-click or long-press a message and open Apps",
    ]
    assert research.startswith("**Research**\n`/binaries name`")
    assert "`$ciphey text` or `$ares text`" in typed
    assert "It stores none." in typed
    assert embed.footer.text == theme.FOOTER


async def test_help_leaves_out_what_is_switched_off(bot):
    bot._connection._intents.message_content = False
    assert "$ciphey" not in (await help_embed(bot)).description


async def test_help_finds_new_commands_and_menus(bot):
    group = app_commands.Group(name="new", description="A group")

    @group.command(description="Does something new")
    async def thing(interaction: discord.Interaction, a: str, b: str = "") -> None: ...

    @bot.tree.context_menu(name="Decode")
    async def decode(
        interaction: discord.Interaction, message: discord.Message
    ) -> None: ...

    bot.tree.add_command(group)
    description = (await help_embed(bot)).description
    assert "**Other**" in description
    assert "`/new thing a`: Does something new" in description
    assert "`Decode`: right-click or long-press a message and open Apps" in description
