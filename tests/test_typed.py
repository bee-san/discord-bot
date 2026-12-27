"""$ciphey, $ares and $what, from the message that Discord sends to the answer."""

import asyncio
import gc
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from conftest import check_reply
from test_message_text import lines, origin_trial_token

from uhb import theme
from uhb.bot import UltimateHackingBot, run
from uhb.config import Config
from uhb.logging_config import setup_logging
from uhb.services.ciphey import Answer, Ciphey
from uhb.services.identify import Guess, HashType, Identified
from uhb.typed import DECODE, IDENTIFY, parse

SERVER, CHANNEL, MESSAGE, PERSON, BOT = 10, 20, 30, 40, 2
BASE64 = "aGVsbG8gdGhlcmU="
MD5 = "5f4dcc3b5aa765d61d8327deb882cf99"
AUTUMN = "zoybkgpeotgfyzeydtgtcewyzeomipywbsocugtczncpgngzk"
CRAWFISH = "whatarethenamesofkiryuschikcenandichibanscrawfish"
DECODED = Answer("decoded", 1, "hello there", ("Base64",), 0.95)
NEEDED = discord.Permissions(
    view_channel=True,
    send_messages=True,
    embed_links=True,
    attach_files=True,
    read_message_history=True,
)


@pytest.mark.parametrize(
    ("content", "typed"),
    [
        ("$ciphey abc", (DECODE, "abc")),
        ("$CIPHEY abc def", (DECODE, "abc def")),
        ("$Ciphey\n```\nabc\n```", (DECODE, "```\nabc\n```")),
        ("$ciphey", (DECODE, "")),
        ("$ciphey  ", (DECODE, "")),
        ("$ares abc", (DECODE, "abc")),
        ("$what abc", (IDENTIFY, "abc")),
        ("$cipheyabc", None),
        ("$ciphey-abc", None),
        ("$whatever abc", None),
        ("$ ciphey abc", None),
        ("I like $ciphey abc", None),
        ("\n$ciphey abc", None),
        ("$help", None),
        ("$100", None),
        ("", None),
    ],
)
def test_what_counts_as_a_command(content, typed):
    assert parse(content) == typed


@pytest.fixture
def sent(monkeypatch):
    """Replaces what goes to Discord: the replies of the bot, and changes to them."""
    calls = SimpleNamespace(send=[], edit=[], error=None)

    async def send(self, content=None, **kwargs):
        if calls.error:
            raise calls.error
        if content is None:
            check_reply(kwargs)
        calls.send.append({"content": content, **kwargs})
        return SimpleNamespace(id=99)

    async def edit(self, **kwargs):
        assert self.id == 99
        check_reply(kwargs)
        calls.edit.append(kwargs)

    monkeypatch.setattr(discord.abc.Messageable, "send", send)
    monkeypatch.setattr(discord.PartialMessage, "edit", edit)
    return calls


@pytest.fixture
async def bot(monkeypatch, sent):
    bot = UltimateHackingBot(Config(token="secret"))
    monkeypatch.setattr(bot.tree, "sync", AsyncMock(return_value=[]))
    bot._connection.user = MagicMock(id=BOT)
    async with bot:
        await bot.setup_hook()
        bot.get_cog("Crypto").ciphey_runner = MagicMock(
            decode=AsyncMock(return_value=DECODED),
            identify=AsyncMock(return_value=Identified()),
        )
        join(bot, NEEDED)
        yield bot


@pytest.fixture
def ciphey(bot):
    return bot.get_cog("Crypto").ciphey_runner


def join(bot, permissions):
    """Put the bot in a server where it has these permissions."""
    everyone = {
        "id": str(SERVER),
        "name": "@everyone",
        "permissions": str(permissions.value),
        "position": 0,
        "colors": {"primary_color": 0},
        "color": 0,
        "hoist": False,
        "managed": False,
        "mentionable": False,
        "flags": 0,
    }
    channel = {"id": str(CHANNEL), "type": 0, "name": "bots", "position": 0}
    me = {"user": person(BOT, bot=True), "roles": [], "joined_at": None, "flags": 0}
    server = {"id": str(SERVER), "name": "s", "owner_id": "1", "features": []}
    bot._connection._add_guild_from_data(
        {
            **server,
            "roles": [everyone],
            "channels": [channel],
            "members": [me],
            "member_count": 1,
        }
    )


def person(number, **fields):
    name = {"username": f"p{number}", "discriminator": "0", "avatar": None}
    return {"id": str(number), **name, **fields}


def message(content, *, author=None, server=True, **fields):
    data = {
        "id": str(MESSAGE),
        "channel_id": str(CHANNEL),
        "author": author or person(PERSON),
        "content": content,
        "timestamp": "2026-12-25T00:00:00+00:00",
        "edited_timestamp": None,
        "tts": False,
        "mention_everyone": False,
        "mentions": [],
        "mention_roles": [],
        "attachments": [],
        "embeds": [],
        "pinned": False,
        "type": 0,
        **fields,
    }
    if server:
        data["guild_id"] = str(SERVER)
        data["member"] = {"roles": [], "joined_at": None, "flags": 0}
    return data


def reply_to(original):
    """The fields of a message that replies to another one."""
    ids = {"message_id": "5", "channel_id": str(CHANNEL), "guild_id": str(SERVER)}
    return {"type": 19, "message_reference": ids, "referenced_message": original}


async def receive(bot, data):
    """What discord.py does with a message from Discord."""
    bot._connection.parse_message_create(data)
    running = [
        task
        for task in asyncio.all_tasks()
        if (task.get_name() or "").startswith("discord.py: on_message")
    ]
    await asyncio.gather(*running)


# What the bot takes


@pytest.mark.parametrize("command", ["$ciphey", "$CIPHEY", "$ares"])
async def test_it_answers_like_the_slash_command(bot, ciphey, sent, command):
    await receive(bot, message(f"{command} {BASE64}"))
    ciphey.decode.assert_awaited_once_with(BASE64, None)
    (status,) = sent.send
    assert theme.DECRYPTING in status["embed"].title
    # A reply that pings nobody and that everybody sees
    assert status["reference"].message_id == MESSAGE
    assert status["reference"].fail_if_not_exists is False
    assert status["mention_author"] is False
    assert "ephemeral" not in status
    (answer,) = sent.edit

    slash = MagicMock(extras={}, command=None)
    slash.response.send_message = AsyncMock()
    slash.edit_original_response = AsyncMock()
    cog = bot.get_cog("Crypto")
    await cog.ciphey.callback(cog, slash, BASE64)
    expected = slash.edit_original_response.await_args.kwargs
    assert answer["embed"].to_dict() == expected["embed"].to_dict()
    assert answer.keys() == expected.keys()


async def test_what_identifies(bot, ciphey, sent):
    ciphey.identify.return_value = Identified(
        guesses=(Guess("hash", "MD5", 0.9),), hashes=(HashType("MD5", 0),)
    )
    await receive(bot, message(f"$what {MD5}"))
    ciphey.identify.assert_awaited_once_with(MD5)
    (answer,) = sent.edit
    assert "MD5" in answer["embed"].title
    assert [item.label for item in answer["view"].children] == ["Crack"]
    # The buttons are for the person who typed the command.
    assert answer["view"]._asked.user.id == PERSON


async def test_direct_messages(bot, ciphey, sent):
    await receive(bot, message(f"$ciphey {BASE64}", server=False))
    ciphey.decode.assert_awaited_once()
    assert len(sent.edit) == 1


@pytest.mark.parametrize(
    "ignored",
    [
        message("hello there"),
        message(f"<@{BOT}> ciphey {BASE64}"),
        message(f"look: $ciphey {BASE64}"),
        message(f"$ciphey {BASE64}", author=person(PERSON, bot=True)),
        message(f"$ciphey {BASE64}", author=person(BOT, bot=True)),
        message(f"$ciphey {BASE64}", webhook_id="8"),
        # The news that somebody pinned something, joined and so on
        message(f"$ciphey {BASE64}", type=6),
    ],
)
async def test_everything_else_is_dropped(bot, ciphey, sent, caplog, ignored):
    caplog.set_level(logging.DEBUG, logger="uhb")
    await receive(bot, ignored)
    ciphey.decode.assert_not_awaited()
    assert not sent.send
    assert not caplog.records


async def test_without_a_text_it_says_how(bot, ciphey, sent):
    await receive(bot, message("$ciphey"))
    ciphey.decode.assert_not_awaited()
    (answer,) = sent.send
    assert "reply to a message" in answer["embed"].description
    assert answer["embed"].description.count("\n") == 1  # before the link


# Replies


async def test_a_reply_decodes_the_other_message(bot, ciphey, sent):
    other = message(f"what is {BASE64}?", author=person(7))
    await receive(bot, message("$ciphey", **reply_to(other)))
    ciphey.decode.assert_awaited_once_with(BASE64, None)
    assert len(sent.edit) == 1


async def test_a_reply_to_a_token_in_lines(bot, sent):
    bot.get_cog("Crypto").ciphey_runner = Ciphey()
    other = message(f'what is "{lines(origin_trial_token(), 100)}"?')
    await receive(bot, message("$ciphey", **reply_to(other)))
    embed = sent.edit[0]["embed"]
    assert "Decoded" in embed.title
    assert '"origin": "https://a.example"' in embed.description


async def test_a_reply_with_a_text_decodes_the_text(bot, ciphey):
    other = message(MD5, author=person(7))
    await receive(bot, message(f"$ciphey {BASE64}", **reply_to(other)))
    ciphey.decode.assert_awaited_once_with(BASE64, None)


async def test_a_reply_with_what_identifies_the_other_message(bot, ciphey):
    other = message(f"mine is `{MD5}`", author=person(7))
    await receive(bot, message("$what", **reply_to(other)))
    ciphey.identify.assert_awaited_once_with(f"mine is {MD5}")


async def test_a_reply_to_a_message_that_is_gone(bot, ciphey, sent):
    await receive(bot, message("$ciphey", **reply_to(None)))
    ciphey.decode.assert_not_awaited()
    (answer,) = sent.send
    assert "Copy its text" in answer["embed"].description


async def test_the_person_chooses_from_several_parts(bot, ciphey, sent):
    other = message(f"{BASE64} or {MD5}", author=person(7))
    await receive(bot, message("$ciphey", **reply_to(other)))
    ciphey.decode.assert_not_awaited()
    (question,) = sent.send
    (menu,) = question["view"].children
    assert [option.label for option in menu.options] == [MD5, BASE64]


# Limits


async def test_the_cooldown_is_that_of_the_slash_command(bot, ciphey, sent):
    cog = bot.get_cog("Crypto")
    slash = MagicMock()
    slash.user.id = PERSON
    cog.decoding.use(slash)
    for _ in range(5):
        await receive(bot, message(f"$ciphey {BASE64}"))
    assert ciphey.decode.await_count == 2
    # Two answers, and one "Slow down" for the other three
    assert len(sent.send) == 3
    assert "Slow down" in sent.send[-1]["embed"].description
    await receive(bot, message(f"$ciphey {BASE64}", author=person(41)))
    assert ciphey.decode.await_count == 3


async def test_missing_permissions(bot, ciphey, sent):
    join(bot, discord.Permissions(view_channel=True, send_messages=True))
    await receive(bot, message(f"$ciphey {BASE64}"))
    ciphey.decode.assert_not_awaited()
    (answer,) = sent.send
    text, link = answer["content"].split("\n")
    assert "I need the embed links permission" in text
    assert link == theme.WEBSITE_LINE
    # No preview of the website
    assert answer["suppress_embeds"] is True


async def test_permissions_that_only_some_answers_need(bot, ciphey, sent):
    few = discord.Permissions(view_channel=True, send_messages=True, embed_links=True)
    join(bot, few)
    await receive(bot, message(f"$ciphey {BASE64}"))
    assert sent.send[0]["reference"] is None
    assert "hello there" in sent.edit[0]["embed"].description
    # The whole text would be in a file.
    ciphey.decode.return_value = Answer("decoded", 1, "a " * 4000, ("Base64",), 0.9)
    await receive(bot, message(f"$ciphey {BASE64}"))
    assert "attach files permission" in sent.edit[1]["embed"].description


async def test_a_channel_where_the_bot_can_not_write(bot, ciphey, sent):
    join(bot, discord.Permissions(view_channel=True))
    response = MagicMock(status=403, reason="Forbidden")
    sent.error = discord.Forbidden(response, "Missing Permissions")
    await receive(bot, message(f"$ciphey {BASE64}"))
    ciphey.decode.assert_not_awaited()


# Nothing is kept


def messages_in_memory():
    gc.collect()
    return [item for item in gc.get_objects() if type(item) is discord.Message]


async def test_no_message_is_kept(bot, ciphey, sent):
    ciphey.decode.return_value = Answer("not_found", 1)
    before = len(messages_in_memory())
    kept = message("private words")
    bot._connection.parse_message_create(kept)
    assert len(messages_in_memory()) == before + 1  # on its way to the bot
    await receive(bot, message(f"$ciphey {MD5}"))
    # The answer has a button, which holds on to the request.
    assert sent.edit[0]["view"].children
    await asyncio.sleep(0)
    assert len(messages_in_memory()) == before
    assert bot._connection._messages is None


async def test_an_error_does_not_log_the_text(bot, ciphey, sent, caplog):
    ciphey.decode.side_effect = ValueError(f"can't read {BASE64}")
    await receive(bot, message(f"$ciphey {BASE64}"))
    assert "$ciphey by user 40 in guild 10" in caplog.text
    assert "ValueError" in caplog.text
    assert "cryptography.py" in caplog.text
    assert BASE64 not in caplog.text
    assert "report it" in sent.edit[-1]["embed"].description


def test_discord_py_never_logs_what_it_receives():
    library, root = logging.getLogger("discord"), logging.getLogger()
    before, handlers = (library.level, root.level), list(root.handlers)
    try:
        setup_logging("DEBUG")
        assert not logging.getLogger("discord.gateway").isEnabledFor(logging.DEBUG)
    finally:
        library.setLevel(before[0])
        root.setLevel(before[1])
        for handler in set(root.handlers) - set(handlers):
            root.removeHandler(handler)


# The intent


async def test_without_the_intent_the_bot_goes_on(monkeypatch, caplog):
    started = []

    async def start(self, token):
        started.append(self.intents.message_content)
        if self.intents.message_content:
            raise discord.PrivilegedIntentsRequired(None)

    monkeypatch.setattr(UltimateHackingBot, "start", start)
    await run(Config(token="secret"))
    assert started == [True, False]
    (warning,) = caplog.records
    assert warning.levelno == logging.WARNING
    assert "Message Content Intent" in warning.getMessage()


# These run the real Ciphey.


async def test_the_message_of_autumn():
    answer = await Ciphey(timeout=10).decode(AUTUMN)
    assert (answer.status, answer.plaintext) == ("decoded", CRAWFISH)
    assert answer.path == ("Reverse", "Affine (key a=25, b=6)")


async def test_a_remark_behind_the_text():
    answer = await Ciphey(timeout=10).decode(f"{AUTUMN} is meant to work")
    (part,) = answer.parts
    assert (part.text, part.plaintext) == (AUTUMN, CRAWFISH)


async def test_a_text_of_several_words_is_decoded_as_a_whole():
    answer = await Ciphey().decode("Zrrg zr ng gur byq oevqtr ng zvqavtug")
    assert answer.plaintext == "Meet me at the old bridge at midnight"
    assert answer.parts == ()
