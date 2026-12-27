"""The menus of a message, from what Discord sends to what the bot answers."""

import asyncio
import json
import time
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from conftest import check_reply
from test_message_text import lines, origin_trial_token

from uhb import buttons, theme
from uhb.bot import UltimateHackingBot
from uhb.config import Config
from uhb.services import cracking
from uhb.services.ciphey import Answer, Part
from uhb.services.identify import Guess, HashType, Identified

MD5 = "5f4dcc3b5aa765d61d8327deb882cf99"
SHA1 = "5baa61e4c9b93f3f0682250b6cf8331b7ee68fd8"
BASE64 = "aGVsbG8gdGhlcmU="
DECODE, IDENTIFY = "Decode with Ciphey", "What is this?"
DECODED = Answer("decoded", 1, "hello there", ("Base64",), 0.95)

SERVER, CHANNEL, MESSAGE, PERSON = 10, 20, 30, 40
MAY_POST = discord.Permissions(send_messages=True, use_external_apps=True)


@pytest.fixture
def sent(monkeypatch):
    """Replaces what answers an interaction. Returns the arguments it was called with."""
    calls = {}

    def replace(owner, name, before=lambda _: None):
        calls[name] = []

        async def fake(self, *args, **kwargs):
            before(self)
            if name != "delete_original_response":
                check_reply(kwargs)
            calls[name].append(kwargs)

        monkeypatch.setattr(owner, name, fake)

    def respond(response):
        response._response_type = discord.InteractionResponseType.channel_message

    replace(discord.InteractionResponse, "send_message", respond)
    replace(discord.Interaction, "edit_original_response")
    replace(discord.Interaction, "delete_original_response")
    return calls.__getitem__


@pytest.fixture
async def bot(monkeypatch, http, sent):
    bot = UltimateHackingBot(Config(token="secret"))
    monkeypatch.setattr(bot.tree, "sync", AsyncMock(return_value=[]))
    bot._connection.user = MagicMock(id=2)
    async with bot:
        await bot.setup_hook()
        cog = bot.get_cog("Crypto")
        cog.weakpass = cracking.Weakpass(http)
        cog.ciphey_runner = MagicMock(
            decode=AsyncMock(return_value=DECODED),
            identify=AsyncMock(return_value=Identified()),
        )
        yield bot


@pytest.fixture
def ciphey(bot):
    return bot.get_cog("Crypto").ciphey_runner


def message(content="", **fields):
    return {
        "id": str(MESSAGE),
        "channel_id": str(CHANNEL),
        "author": {"id": "7", "username": "a", "discriminator": "0", "avatar": None},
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


FILE = {"id": "1", "filename": "a.txt", "size": 9, "url": "u", "proxy_url": "u"}


def interaction(bot, *, server=True, owners=None, permissions=MAY_POST, **fields):
    """What discord.py makes of an interaction from Discord."""
    user = {"id": str(PERSON), "username": "eve", "discriminator": "0", "avatar": None}
    data = {
        "id": "1",
        "application_id": "2",
        "token": "t",
        "version": 1,
        "type": 2,
        "channel": {
            "id": str(CHANNEL),
            "type": 0 if server else 3,
            "name": "general",
            "position": 0,
        },
        "authorizing_integration_owners": owners or {"0": str(SERVER)},
        "attachment_size_limit": 0,
        "entitlements": [],
        **fields,
    }
    if server:
        data["guild_id"] = str(SERVER)
        data["guild"] = {"id": str(SERVER), "features": [], "locale": "en-US"}
        data["member"] = {
            "user": user,
            "roles": [],
            "permissions": str(permissions.value),
            "joined_at": "2026-01-01T00:00:00+00:00",
            "deaf": False,
            "mute": False,
            "flags": 0,
        }
    else:
        data["channel"]["recipients"] = []
        data["user"] = user
    return discord.Interaction(data=data, state=bot._connection)


async def right_click(bot, menu, clicked, **options):
    data = {
        "id": "3",
        "name": menu,
        "type": 3,
        "target_id": str(MESSAGE),
        "resolved": {"messages": {str(MESSAGE): clicked}},
    }
    await bot.tree._call(interaction(bot, data=data, **options))


async def press(bot, item, *, values=(), user=PERSON, **options):
    data = {"custom_id": item.custom_id, "component_type": item.type.value}
    pressed = interaction(bot, type=3, data={**data, "values": values}, **options)
    pressed.user = MagicMock(id=user, display_name="Eve")
    await item.view._scheduled_task(item, pressed)
    return pressed


def labels(view):
    return [item.label for item in view.children]


# What is read


@pytest.mark.parametrize(
    ("clicked", "text"),
    [
        (message(f"what is {BASE64}?"), BASE64),
        (message(f"look:\n```txt\n{BASE64}\n```"), BASE64),
        (message(f"see\n{lines(origin_trial_token(), 100)}"), origin_trial_token()),
        (message("uryyb gurer"), "uryyb gurer"),
        # An embed, but not the preview of a link
        (message(embeds=[{"type": "rich", "description": BASE64}]), BASE64),
        (
            message(
                "uryyb gurer",
                embeds=[{"type": "article", "title": "News", "description": MD5}],
            ),
            "uryyb gurer",
        ),
        (
            message(
                embeds=[
                    {
                        "type": "rich",
                        "title": "Challenge",
                        "fields": [{"name": "Cipher", "value": f"`{BASE64}`"}],
                    }
                ]
            ),
            BASE64,
        ),
        # A forwarded message has no text of its own.
        (message(message_snapshots=[{"message": message(BASE64)}]), BASE64),
        (message(BASE64, attachments=[FILE]), BASE64),
        (message("a1B2" * 1000), "a1B2" * 1000),
    ],
)
async def test_the_right_part_is_decoded(bot, ciphey, sent, clicked, text):
    await right_click(bot, DECODE, clicked)
    ciphey.decode.assert_awaited_once_with(text, None)
    (status,) = sent("send_message")
    assert theme.DECRYPTING in status["embed"].title
    assert status["ephemeral"] is True
    embed = sent("edit_original_response")[0]["embed"]
    assert embed.description.startswith("```\nhello there\n```")
    assert [field.name for field in embed.fields] == ["Text", "Path"]
    assert text[:200] in embed.fields[0].value
    assert "Base64" in embed.fields[1].value


@pytest.mark.parametrize("menu", [DECODE, IDENTIFY])
@pytest.mark.parametrize(
    ("clicked", "reason"),
    [
        (message(attachments=[FILE]), "doesn't open files"),
        (message(), "no text in this message"),
        (message("<@7> <:hi:8>"), "no text in this message"),
        (message(embeds=[{"type": "image", "url": "u"}]), "no text in this message"),
    ],
)
async def test_a_message_without_text(bot, ciphey, sent, menu, clicked, reason):
    await right_click(bot, menu, clicked)
    (answer,) = sent("send_message")
    assert reason in answer["embed"].description
    assert answer["ephemeral"] is True
    ciphey.decode.assert_not_awaited()
    ciphey.identify.assert_not_awaited()


async def test_the_whole_message_is_identified(bot, ciphey):
    ciphey.identify.return_value = Identified(inside=("10.0.0.1: IP",))
    await right_click(bot, IDENTIFY, message("<@7> see ||10.0.0.1|| and `x`"))
    ciphey.identify.assert_awaited_once_with("see 10.0.0.1 and x")


async def test_nothing_to_decode(bot, ciphey, sent):
    ciphey.decode.return_value = Answer("not_found", 1)
    await right_click(bot, DECODE, message("lol"))
    (answer,) = sent("edit_original_response")
    assert theme.SIGNAL_LOST in answer["embed"].title
    assert "lol" in answer["embed"].fields[0].value
    # There is nothing to share.
    assert "view" not in answer


async def test_the_parts_that_ciphey_found_are_shown_once(bot, ciphey, sent):
    parts = (Part("aGk=", "hi", ("Base64",)),)
    ciphey.decode.return_value = Answer("plain", 1, "see aGk=", parts=parts)
    await right_click(bot, DECODE, message("see aGk="))
    (answer,) = sent("edit_original_response")
    names = [field.name for field in answer["embed"].fields]
    assert names == ["Encoded part", "Path"]


async def test_the_menus_have_the_cooldowns_of_the_commands(bot, ciphey, sent):
    for _ in range(4):
        await right_click(bot, DECODE, message(BASE64))
    assert ciphey.decode.await_count == 3
    assert "Slow down" in sent("send_message")[-1]["embed"].description
    for _ in range(6):
        await right_click(bot, IDENTIFY, message(BASE64))
    assert ciphey.identify.await_count == 5


async def test_an_error_names_the_menu_and_not_the_text(bot, ciphey, caplog):
    ciphey.decode.side_effect = ValueError("broken")
    await right_click(bot, DECODE, message(BASE64))
    assert 'the menu "Decode with Ciphey" by user 40 in guild 10' in caplog.text
    assert BASE64 not in caplog.text


# Several parts


async def test_the_person_chooses_a_part(bot, ciphey, sent):
    await right_click(bot, DECODE, message(f"{BASE64} or {MD5}"))
    ciphey.decode.assert_not_awaited()
    (question,) = sent("send_message")
    assert question["ephemeral"] is True
    assert "2 parts" in question["embed"].description
    (menu,) = question["view"].children
    assert [option.label for option in menu.options] == [MD5, BASE64]

    await press(bot, menu, values=["1"])
    ciphey.decode.assert_awaited_once_with(BASE64, None)
    assert sent("send_message")[-1]["ephemeral"] is True
    # The menu is still there for another part, until the cooldown.
    assert not question["view"].is_finished()
    for _ in range(3):
        await press(bot, menu, values=["0"])
    assert ciphey.decode.await_count == 3
    assert "Slow down" in sent("send_message")[-1]["embed"].description

    await question["view"].on_timeout()
    assert len(sent("delete_original_response")) == 1


async def test_a_menu_fits_discords_limits(bot, sent):
    codes = [f"```{'x1' * 60}\n{number}```" for number in range(30)]
    embeds = [{"type": "rich", "description": "".join(codes[15:])}]
    await right_click(bot, DECODE, message("".join(codes[:15]), embeds=embeds))
    (question,) = sent("send_message")
    (menu,) = question["view"].children
    assert len(menu.options) == 25
    assert all(len(option.label) == 100 for option in menu.options)
    assert "The menu has the first 25." in question["embed"].description


async def test_a_message_with_hashes_and_encoded_text(bot, ciphey, http, sent):
    http.answers[cracking.URL.format(hash=SHA1)] = json.dumps(
        {"type": "sha1", "pass": "password"}
    )
    ciphey.identify.return_value = Identified(
        guesses=(Guess("plaintext", "English text", 0.9),),
        inside=(f"{MD5}: could be a hash (MD5)",),
        has_encoded_part=True,
        has_hash=True,
    )
    await right_click(bot, IDENTIFY, message(f"{MD5} {SHA1} {BASE64}"))
    answer = sent("edit_original_response")[0]
    assert answer["embed"].title == "◈ Looks like text with a hash in it"
    view = answer["view"]
    assert labels(view) == ["Crack", "Decode", "Share"]
    crack, decode, _ = view.children

    # There is one encoded part, so it is decoded at once.
    await press(bot, decode)
    ciphey.decode.assert_awaited_once_with(BASE64, None)
    assert labels(view) == ["Crack", "Share"]

    # There are two hashes.
    await press(bot, crack)
    question = sent("send_message")[-1]
    assert "2 hashes" in question["embed"].description
    (menu,) = question["view"].children
    await press(bot, menu, values=["1"])
    answer = sent("edit_original_response")[-1]
    assert answer["embed"].title == "◈ Cracked SHA1"
    assert labels(answer["view"]) == ["Share"]


async def test_a_hash_that_can_not_be_looked_up(bot, ciphey, sent):
    ciphey.identify.return_value = Identified(
        guesses=(Guess("plaintext", "English text", 0.9),),
        inside=("$2a$05$x: could be a hash (bcrypt)",),
        has_hash=True,
    )
    await right_click(bot, IDENTIFY, message("mine is $2a$05$x"))
    answer = sent("edit_original_response")[0]
    assert "with a hash in it" in answer["embed"].title
    assert "nothing to decode" not in answer["embed"].description
    assert labels(answer["view"]) == ["Share"]


# Share


async def answer_view(bot, sent, **options):
    await right_click(bot, DECODE, message(BASE64), **options)
    return sent("edit_original_response")[0].get("view")


async def test_share_posts_the_answer(bot, sent):
    view = await answer_view(bot, sent)
    (share,) = view.children
    await press(bot, share)
    post = sent("send_message")[-1]
    # It is for everybody.
    assert post["ephemeral"] is False
    link = f"https://discord.com/channels/{SERVER}/{CHANNEL}/{MESSAGE}"
    assert post["content"] == f"From {link}"
    assert post["embed"].author.name == "Shared by Eve"
    assert "hello there" in post["embed"].description
    # The button is gone.
    assert sent("edit_original_response")[-1] == {"view": None}
    assert view.is_finished()


async def test_a_shared_answer_does_not_speak_of_buttons(bot, ciphey, sent):
    ciphey.identify.return_value = Identified(
        guesses=(Guess("encoding", "Base64", 0.9, ("it decodes to text",)),)
    )
    await right_click(bot, IDENTIFY, message(BASE64))
    answer = sent("edit_original_response")[0]
    assert "Press Decode" in answer["embed"].description
    decode, share = answer["view"].children
    await press(bot, share)
    post = sent("send_message")[-1]
    assert post["embed"].title == "◈ Looks like Base64"
    assert "Press" not in post["embed"].description
    # The other button stays.
    assert answer["view"].children == [decode]
    assert sent("edit_original_response")[-1] == {"view": answer["view"]}


async def test_a_long_answer_is_shared_with_its_file(bot, ciphey, sent):
    text = "hello " * 1000
    ciphey.decode.return_value = Answer("decoded", 1, text, ("Base64",), 0.95)
    view = await answer_view(bot, sent)
    first = sent("edit_original_response")[0]["attachments"][0]
    first.close()  # as after sending it
    await press(bot, view.children[0])
    post = sent("send_message")[-1]
    assert post["file"].filename == "result.txt"
    assert post["file"].fp.read().decode() == text


async def test_the_longest_shared_answer_fits_into_a_message(bot, ciphey, sent):
    ciphey.decode.return_value = Answer(
        "decoded", 1, "`" * 9000, ("JWT", *["Base64"] * 500), 0.5
    )
    await right_click(bot, DECODE, message("a1B2" * 1000))
    (share,) = sent("edit_original_response")[0]["view"].children
    pressed = await press(bot, share)
    assert pressed
    assert len(sent("send_message")[-1]["embed"]) + 32 <= 6000


async def test_only_the_person_who_asked_can_share(bot, sent):
    view = await answer_view(bot, sent)
    await press(bot, view.children[0], user=99)
    answer = sent("send_message")[-1]
    assert "Only the person who asked" in answer["embed"].description
    assert answer["ephemeral"] is True
    assert labels(view) == ["Share"]


NOT_A_MEMBER = {"1": str(PERSON)}
THREAD = {
    "id": str(CHANNEL),
    "type": 11,
    "name": "thread",
    "parent_id": "21",
    "owner_id": "7",
    "message_count": 1,
    "member_count": 1,
    "thread_metadata": {
        "archived": False,
        "auto_archive_duration": 60,
        "archive_timestamp": "2026-12-25T00:00:00+00:00",
        "locked": False,
    },
}


@pytest.mark.parametrize(
    ("options", "can_share"),
    [
        ({"server": False, "owners": NOT_A_MEMBER}, True),
        ({"owners": NOT_A_MEMBER}, True),
        # Discord would hide the post.
        (
            {
                "owners": NOT_A_MEMBER,
                "permissions": discord.Permissions(send_messages=True),
            },
            False,
        ),
        ({"permissions": discord.Permissions(send_messages=True)}, True),
        # The bot must not post for somebody who can't.
        ({"permissions": discord.Permissions(use_external_apps=True)}, False),
        ({"permissions": MAY_POST, "channel": THREAD}, False),
        (
            {
                "permissions": discord.Permissions(send_messages_in_threads=True),
                "channel": THREAD,
            },
            True,
        ),
    ],
)
async def test_who_can_share_and_where(bot, sent, options, can_share):
    view = await answer_view(bot, sent, **options)
    assert (view is not None) is can_share


async def test_the_link_to_a_direct_message(bot, sent):
    view = await answer_view(bot, sent, server=False, owners=NOT_A_MEMBER)
    await press(bot, view.children[0], server=False, owners=NOT_A_MEMBER)
    content = sent("send_message")[-1]["content"]
    assert content == f"From https://discord.com/channels/@me/{CHANNEL}/{MESSAGE}"


async def test_somebody_who_may_not_post_any_more(bot, sent):
    view = await answer_view(bot, sent)
    await press(bot, view.children[0], permissions=discord.Permissions.none())
    answer = sent("send_message")[-1]
    assert "can't post in this channel" in answer["embed"].description
    assert answer["ephemeral"] is True


# The end of the buttons


async def test_discord_py_knows_which_buttons_are_left(bot, ciphey, sent, monkeypatch):
    ciphey.identify.return_value = Identified(
        guesses=(Guess("encoding", "Base64", 0.9, ("it decodes to text",)),)
    )
    await right_click(bot, IDENTIFY, message(BASE64))
    view = sent("edit_original_response")[0]["view"]
    decode, share = view.children
    state = bot._connection
    state.store_view(view, 42)

    async def edit(self, view):
        # What discord.py does after the answer of Discord
        if view and not view.is_finished():
            state.store_view(view, 42)

    monkeypatch.setattr(discord.Interaction, "edit_original_response", edit)

    async def dispatch(item):
        pressed = interaction(bot, type=3, data={"custom_id": item.custom_id})
        pressed.message = MagicMock(id=42)
        before = len(sent("send_message"))
        state._view_store.dispatch_view(2, item.custom_id, pressed)
        async with asyncio.timeout(5):
            while len(sent("send_message")) == before:  # noqa: ASYNC110
                await asyncio.sleep(0.01)
        await asyncio.sleep(0.01)
        return sent("send_message")[-1]["embed"]

    assert (await dispatch(share)).author.name == "Shared by eve"
    assert "has expired" in (await dispatch(share)).description
    assert theme.DECRYPTING in (await dispatch(decode)).title
    assert "has expired" in (await dispatch(decode)).description
    assert view.is_finished()


async def test_a_press_does_not_keep_the_buttons_longer(bot, ciphey, sent, monkeypatch):
    ciphey.identify.return_value = Identified(
        guesses=(Guess("hash", "MD5", 0.9),), hashes=(HashType("MD5", 0),)
    )
    await right_click(bot, IDENTIFY, message(MD5))
    view = sent("edit_original_response")[0]["view"]
    assert labels(view) == ["Crack", "Share"]
    now = time.monotonic()
    monkeypatch.setattr(buttons.time, "monotonic", lambda: now + 500)
    await press(bot, view.children[0])
    assert view.timeout == pytest.approx(buttons.EXPIRES_SECONDS - 500, abs=5)
    assert labels(view) == ["Share"]
    await view.on_timeout()
    assert sent("edit_original_response")[-1] == {"view": None}
