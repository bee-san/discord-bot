"""/ciphey, /crack and /identify, and the buttons that lead from one to another."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from conftest import check_reply

from uhb import theme
from uhb.bot import UltimateHackingBot
from uhb.buttons import EXPIRES_SECONDS, ExpiredButtons
from uhb.config import Config
from uhb.services import cracking
from uhb.services.ciphey import Answer, Part, Reading
from uhb.services.identify import Guess, HashType, Identified

MD5 = "5f4dcc3b5aa765d61d8327deb882cf99"
BASE64 = Guess("encoding", "Base64", 0.92, ("it decodes to text",))


@pytest.fixture
async def bot(monkeypatch, http):
    bot = UltimateHackingBot(Config(token="secret"))
    monkeypatch.setattr(bot.tree, "sync", AsyncMock(return_value=[]))
    async with bot:
        await bot.setup_hook()
        cog = bot.get_cog("Crypto")
        cog.weakpass = cracking.Weakpass(http)
        cog.ciphey_runner = MagicMock(
            decode=AsyncMock(return_value=Answer("not_found", 1.0)),
            identify=AsyncMock(return_value=Identified()),
        )
        yield bot


@pytest.fixture
def cog(bot):
    return bot.get_cog("Crypto")


def interaction(user=123):
    fake = MagicMock(extras={}, command=None)
    fake.user.id = user
    done = []
    fake.response.is_done = lambda: bool(done)

    def respond(**reply):
        check_reply(reply)
        done.append(True)

    fake.response.send_message = AsyncMock(side_effect=respond)
    fake.edit_original_response = AsyncMock(side_effect=lambda **r: check_reply(r))
    fake.followup.send = AsyncMock(side_effect=lambda **r: check_reply(r))
    return fake


def reply(fake):
    """The embed and the view of the answer."""
    changes = fake.edit_original_response.await_args_list[0].kwargs
    return changes["embed"], changes.get("view")


def button(view):
    (item,) = view.children
    return item


async def press(view, fake):
    """What discord.py does with a press."""
    await view._scheduled_task(button(view), fake)


async def ask(cog, command, text, **options):
    fake = interaction()
    await getattr(cog, command).callback(cog, fake, text, **options)
    return fake


# /ciphey


async def test_the_result_comes_before_the_path_and_the_time(cog):
    cog.ciphey_runner.decode.return_value = Answer(
        "decoded", 0.43, "hello", ("Base64", "Vigenere (key ```)"), 0.9
    )
    embed, view = reply(await ask(cog, "ciphey", "`x`"))
    cog.ciphey_runner.decode.assert_awaited_once_with("x", None)
    assert embed.description.startswith("```\nhello\n```")
    (path,) = embed.fields
    assert "Base64 → Vigenere" in path.value
    assert path.value.count("```") == 2
    assert path.value.endswith(f"Solved in 0.4 seconds.\n{theme.WEBSITE_LINE}")
    assert view is None


async def test_a_doubtful_answer_says_so(cog):
    cog.ciphey_runner.decode.return_value = Answer(
        "decoded", 1, "dog", ("Base64",), 0.6
    )
    embed, _ = reply(await ask(cog, "ciphey", "x"))
    assert "60% sure" in embed.fields[1].value


async def test_a_decoded_token_says_that_it_was_not_checked(cog):
    cog.ciphey_runner.decode.return_value = Answer("decoded", 1, "{}", ("JWT",), 0.95)
    embed, _ = reply(await ask(cog, "ciphey", "x"))
    assert "not checked" in embed.fields[1].value


async def test_a_crib_reaches_ciphey(cog):
    await ask(cog, "ciphey", "x", crib="flag{")
    cog.ciphey_runner.decode.assert_awaited_once_with("x", "flag{")


async def test_plain_text_says_so(cog):
    cog.ciphey_runner.decode.return_value = Answer("plain", 1, "hello", kind="Words")
    embed, view = reply(await ask(cog, "ciphey", "hello"))
    assert embed.title == "◆ Already readable"
    assert "English" in embed.description
    assert view is None


async def test_the_encoded_parts_of_a_text_are_decoded(cog):
    parts = (Part("aGk=", "hi", ("Base64",)), Part("zzz"), Part("796f", "yo", ("Hex",)))
    cog.ciphey_runner.decode.return_value = Answer("plain", 1, "text", parts=parts)
    embed, _ = reply(await ask(cog, "ciphey", "see aGk= zzz 796f"))
    assert embed.description.startswith("```\nhi\nyo\n```")
    assert "aGk=\n796f" in embed.fields[0].value
    assert "Base64\nHex" in embed.fields[1].value


async def test_a_hash_can_be_cracked_with_a_button(cog, http):
    http.answers[cracking.URL.format(hash=MD5)] = json.dumps(
        {"type": "md5", "pass": "password"}
    )
    cog.ciphey_runner.decode.return_value = Answer(
        "not_found", 1, hashes=(HashType("MD5", 0), HashType("MD4", 900))
    )
    asked = await ask(cog, "ciphey", MD5)
    embed, view = reply(asked)
    assert embed.title == "◆ Looks like a hash: MD5"
    assert "It could also be MD4." in embed.description
    assert "Press Crack" in embed.description
    assert button(view).label == "Crack"

    pressed = interaction()
    await press(view, pressed)
    embed, _ = reply(pressed)
    assert embed.title == "◈ Cracked MD5"
    assert embed.description.startswith("```\npassword\n```")
    assert "Looked up" in embed.fields[0].value
    assert "[Weakpass](https://weakpass.com)" in embed.fields[0].value
    # The button is gone, and a second press does nothing.
    assert asked.edit_original_response.await_args.kwargs == {"view": None}
    assert view.is_finished()


async def test_a_hash_that_weakpass_does_not_have(cog):
    cog.ciphey_runner.decode.return_value = Answer(
        "not_found", 1, hashes=(HashType("bcrypt", 3200),)
    )
    embed, view = reply(await ask(cog, "ciphey", "$2a$05$x"))
    assert "`-m 3200` for bcrypt" in embed.description
    assert view is None


@pytest.mark.parametrize(
    ("status", "reason"),
    [("not_found", "None of them gives"), ("timed_out", "ran out of time")],
)
async def test_a_failure_says_why_and_what_to_do(cog, status, reason):
    guess = Guess("random", "Random or encrypted data", 0.3)
    cog.ciphey_runner.decode.return_value = Answer(status, 9.96, guesses=(guess,))
    embed, view = reply(await ask(cog, "ciphey", "x"))
    assert theme.SIGNAL_LOST in embed.title
    assert reason in embed.description
    assert "10.0 seconds" in embed.description
    assert "random or encrypted" in embed.description
    assert 1 <= embed.description.count("\n- ") <= 3
    assert view is None


async def test_a_hash_below_an_encoding(cog):
    guess = Guess("encoding", "Base64", 0.6, preview=MD5)
    cog.ciphey_runner.decode.return_value = Answer("not_found", 1, guesses=(guess,))
    embed, view = reply(await ask(cog, "ciphey", "NWY0", crib="abc"))
    assert button(view).label == "Crack"
    assert embed.description.count("\n- ") == 3


async def test_a_decoded_hash_can_be_cracked(cog):
    cog.ciphey_runner.decode.return_value = Answer(
        "decoded", 1, MD5, ("Base64",), 0.95, kind="Hash with 32 digits, like MD5"
    )
    embed, view = reply(await ask(cog, "ciphey", "x"))
    assert embed.title == "◈ Decoded"
    assert "only cracked" in embed.fields[1].value
    assert button(view).label == "Crack"


# What is no plaintext never looks like one


HOSTILE = "``` @everyone [x](https://example.com) **b**"


def assert_unsure(embed):
    """The embed is no solved one, and nothing in it can format or be too long."""
    assert embed.colour.value == theme.CYAN
    assert "ACCESS GRANTED" not in str(embed.to_dict())
    assert len(embed) <= 6000
    assert len(embed.description) <= 4096
    for text in (embed.description, *(field.value for field in embed.fields)):
        # What is between the code blocks is only the bot's own.
        outside = "".join(text.split("```")[::2])
        assert text.count("```") % 2 == 0
        assert "@" not in outside
        assert "example.com" not in outside
    assert all(len(field.value) <= 1024 for field in embed.fields)


async def test_the_layers_around_something_unreadable(cog):
    cog.ciphey_runner.decode.return_value = Answer(
        "not_found", 1.5, inside=Reading("SO1JF8", ("Reverse", "Base85"))
    )
    embed, view = reply(await ask(cog, "ciphey", "x"))
    assert embed.title == "◆ Partly decoded"
    assert embed.description.startswith("```\nSO1JF8\n```")
    assert "1.5 seconds" in embed.description
    assert "with a `crib`" in embed.description
    (layers,) = embed.fields
    assert (layers.name, layers.value) == (
        "Outer layers",
        f"```\nReverse → Base85\n```\n{theme.WEBSITE_LINE}",
    )
    assert view is None
    assert_unsure(embed)


@pytest.mark.parametrize("decoder", ["JWT", "Origin Trial Token"])
async def test_a_token_without_the_crib_is_readable(cog, decoder):
    contents = '{"feature":"Test"}'
    cog.ciphey_runner.decode.return_value = Answer(
        "not_found", 0.1, inside=Reading(contents, (decoder,))
    )
    embed, _ = reply(await ask(cog, "ciphey", "x", crib="flag"))
    assert embed.title == "◆ Token contents"
    assert embed.description.startswith(f"```\n{contents}\n```")
    assert "Your crib isn't in it" in embed.description
    assert "encrypted" not in str(embed.to_dict())
    assert decoder in embed.fields[0].value
    assert ("signature" in str(embed.to_dict())) == (decoder == "JWT")
    assert_unsure(embed)


async def test_a_text_in_another_language_is_named(cog):
    cog.ciphey_runner.decode.return_value = Answer("plain", 0.1, kind="Words (Polish)")
    embed, _ = reply(await ask(cog, "ciphey", "x"))
    assert "Ciphey reads it as Polish." in embed.description


async def test_a_hash_inside_the_layers_can_be_cracked(cog):
    cog.ciphey_runner.decode.return_value = Answer(
        "not_found",
        1,
        guesses=(Guess("encoding", "Base64", 0.9, preview=f"admin:{MD5}"),),
        inside=Reading(f"admin:{MD5}", ("Base64",)),
    )
    embed, view = reply(await ask(cog, "ciphey", "x"))
    assert "Press Crack" in embed.description
    assert button(view).label == "Crack"


async def test_a_crib_that_is_there_by_chance(cog):
    matches = (Reading("xxTHExx", ("Caesar (key 8)",)), Reading("THEyy", ("ROT47",)))
    cog.ciphey_runner.decode.return_value = Answer("not_found", 1, matches=matches)
    embed, _ = reply(await ask(cog, "ciphey", "x", crib="the"))
    assert theme.SIGNAL_LOST in embed.title
    assert "Use a longer `crib`" in embed.description
    assert "shorter part of the word" not in embed.description
    first, second = embed.fields
    assert first.name == "Possible answer"
    assert "probably by chance" in first.value
    assert "xxTHExx" in first.value
    assert "Caesar (key 8)" in first.value
    assert "THEyy" in second.value
    assert "ACCESS GRANTED" not in str(embed.to_dict())


async def test_an_answer_that_only_the_crib_speaks_for(cog):
    cog.ciphey_runner.decode.return_value = Answer(
        "decoded", 0.2, "Tapaamme", ("Caesar (key 21)",), 0.6, only_crib=True
    )
    embed, view = reply(await ask(cog, "ciphey", "x", crib="tapa"))
    assert embed.title == "◆ Possible answer"
    assert embed.description.startswith("```\nTapaamme\n```")
    assert "Only your crib" in embed.description
    (path,) = embed.fields
    assert "Caesar (key 21)" in path.value
    assert "Solved" not in path.value
    assert view is None
    assert_unsure(embed)


async def test_unsure_answers_are_safe_and_fit(cog):
    long = Reading(HOSTILE * 100, (HOSTILE * 10,) * 5)
    for answer in (
        Answer("timed_out", 10, inside=long, matches=(long,) * 3),
        Answer("not_found", 1, hashes=(HashType("MD5", 0),), matches=(long,) * 3),
        Answer("decoded", 1, long.text, long.path, 0.6, only_crib=True),
    ):
        cog.ciphey_runner.decode.return_value = answer
        fake = interaction(user=answer.status)
        await cog.decode(fake, HOSTILE * 100, crib="x", link="https://discord.com/x")
        embed, _ = reply(fake)
        assert_unsure(embed)
    # What was cut is attached in full.
    (file,) = fake.edit_original_response.await_args_list[0].kwargs["attachments"]
    assert file.fp.getvalue().decode() == long.text


async def test_the_longest_path_fits(cog):
    cog.ciphey_runner.decode.return_value = Answer(
        "decoded", 0.01, "`" * 9000, ("Base64",) * 500, 1
    )
    embed, _ = reply(await ask(cog, "ciphey", "x"))
    (path,) = embed.fields
    assert "less than 0.1 seconds" in path.value


# /crack


async def test_an_unknown_hash(cog):
    cog.ciphey_runner.identify.return_value = Identified(
        guesses=(Guess("hash", "MD5", 0.65),), hashes=(HashType("MD5", 0),)
    )
    embed, view = reply(await ask(cog, "crack", MD5))
    assert "is not in [Weakpass]" in embed.description
    assert "`-m 0` for MD5" in embed.description
    assert view is None


@pytest.mark.parametrize("text", ["aGVsbG8=", "61" * 16])
async def test_something_encoded_can_be_decoded_with_a_button(cog, text):
    cog.ciphey_runner.identify.return_value = Identified(guesses=(BASE64,))
    cog.ciphey_runner.decode.return_value = Answer(
        "decoded", 1, "hello", ("Base64",), 0.9
    )
    embed, view = reply(await ask(cog, "crack", text))
    assert embed.title == "◆ Looks like Base64"
    assert button(view).label == "Decode"
    pressed = interaction()
    await press(view, pressed)
    assert reply(pressed)[0].title == "◈ Decoded"
    cog.ciphey_runner.decode.assert_awaited_once_with(text, None)


async def test_a_hash_of_another_type(cog, http):
    cog.ciphey_runner.identify.return_value = Identified(
        guesses=(Guess("hash", "bcrypt", 0.97),), hashes=(HashType("bcrypt", 3200),)
    )
    embed, view = reply(await ask(cog, "crack", "$2a$05$x"))
    assert embed.title == "◆ Looks like a hash: bcrypt"
    assert "Weakpass only knows" in embed.description
    assert view is None
    assert http.requested == []


async def test_no_hash_at_all(cog):
    cog.ciphey_runner.identify.return_value = Identified(
        guesses=(Guess("plaintext", "English text", 0.9),)
    )
    embed, _ = reply(await ask(cog, "crack", "hello there"))
    assert "English text" in embed.description
    assert "32 hex digits" in embed.description


# /identify


async def test_identify_offers_the_next_step(cog):
    cog.ciphey_runner.identify.return_value = Identified(guesses=(BASE64,))
    embed, view = reply(await ask(cog, "identify", "aGVsbG8="))
    assert embed.title == "◈ Looks like Base64"
    assert embed.description.startswith("Why: it decodes to text.")
    assert button(view).label == "Decode"

    cog.ciphey_runner.identify.return_value = Identified(
        guesses=(Guess("hash", "MD5", 0.65),), hashes=(HashType("MD5", 0, "raw-md5"),)
    )
    embed, view = reply(await ask(cog, "identify", MD5))
    assert embed.title == "◈ Looks like a hash: MD5"
    assert "MD5 (hashcat 0, john raw-md5)" in embed.description
    assert button(view).label == "Crack"


async def test_identify_shows_what_is_inside(cog):
    cog.ciphey_runner.identify.return_value = Identified(
        guesses=(Guess("plaintext", "English text", 0.9),),
        formats=("x" * 5000,),
        inside=("10.0.0.1: IP",),
    )
    embed, view = reply(await ask(cog, "identify", "see 10.0.0.1"))
    assert "10.0.0.1: IP" in embed.description
    assert len(embed.description) <= 4096
    assert view is None


async def test_a_text_with_a_hash_in_it(cog):
    cog.ciphey_runner.identify.return_value = Identified(
        guesses=(Guess("random", "Random or encrypted data", 0.3, ("entropy",)),)
    )
    embed, view = reply(await ask(cog, "identify", f"admin:{MD5}"))
    assert embed.title == "◈ Looks like text with a hash in it"
    assert "entropy" not in embed.description
    assert button(view).label == "Crack"


async def test_nothing_fits(cog):
    with pytest.raises(Exception, match="knows fits this text"):
        await ask(cog, "identify", "zz")


# The buttons


@pytest.fixture
async def asked(cog):
    cog.ciphey_runner.identify.return_value = Identified(guesses=(BASE64,))
    return await ask(cog, "identify", "aGVsbG8=")


async def test_only_the_person_who_asked_can_press(cog, asked):
    _, view = reply(asked)
    stranger = interaction(user=9)
    await press(view, stranger)
    sent = stranger.response.send_message.await_args.kwargs
    assert "Only the person who asked" in sent["embed"].description
    assert sent["ephemeral"] is True
    cog.ciphey_runner.decode.assert_not_awaited()
    assert not view.is_finished()


async def test_the_cooldown_counts_for_the_buttons(cog, asked):
    _, view = reply(asked)
    for _ in range(3):
        await ask(cog, "ciphey", "x")
    pressed = interaction()
    await press(view, pressed)
    sent = pressed.response.send_message.await_args.kwargs
    assert "Slow down" in sent["embed"].description
    assert sent["ephemeral"] is True
    assert cog.ciphey_runner.decode.await_count == 3
    # It can be pressed again later.
    assert not view.is_finished()


async def test_a_press_counts_for_the_cooldown(cog, asked):
    _, view = reply(asked)
    await press(view, interaction())
    await ask(cog, "ciphey", "x")
    await ask(cog, "ciphey", "x")
    with pytest.raises(discord.app_commands.CommandOnCooldown):
        await ask(cog, "ciphey", "x")


async def test_an_error_after_a_press_is_answered(cog, asked, caplog):
    cog.ciphey_runner.decode.side_effect = ValueError("broken")
    pressed = interaction()
    await press(reply(asked)[1], pressed)
    embed, _ = reply(pressed)
    assert "Something went wrong" in embed.description
    assert "a button by user 123" in caplog.text


async def test_a_button_goes_away_in_time(asked):
    _, view = reply(asked)
    # Discord lets the bot change its answer for 15 minutes.
    assert view.timeout == EXPIRES_SECONDS < 14 * 60
    response = MagicMock(status=404, reason="Not Found")
    asked.edit_original_response.side_effect = discord.NotFound(response, "deleted")
    await view.on_timeout()
    assert asked.edit_original_response.await_args.kwargs == {"view": None}


async def test_a_button_from_before_a_restart_is_answered(bot):
    (view,) = bot.persistent_views
    assert isinstance(view, ExpiredButtons)
    for item in view.children:
        fake = interaction()
        await view._scheduled_task(item, fake)
        sent = fake.response.send_message.await_args.kwargs
        assert "has expired" in sent["embed"].description


async def test_discord_py_finds_the_right_button(bot, cog, asked):
    _, view = reply(asked)
    store = bot._connection._view_store
    store.add_view(view, message_id=42)
    custom_id = button(view).custom_id

    async def dispatch():
        pressed = interaction()
        pressed.message.id = 42
        store.dispatch_view(2, custom_id, pressed)
        async with asyncio.timeout(5):
            while not pressed.response.send_message.await_count:  # noqa: ASYNC110
                await asyncio.sleep(0.01)
        return pressed.response.send_message.await_args.kwargs["embed"]

    assert theme.DECRYPTING in (await dispatch()).title
    # It has been used, so the button of ExpiredButtons is what is left.
    assert "has expired" in (await dispatch()).description


# The helpers


async def test_the_helpers_answer_at_once(cog):
    fake = interaction()
    await cog.encode.callback(cog, fake, "Hex", "hi")
    embed = fake.response.send_message.await_args.kwargs["embed"]
    assert embed.description.startswith("```\n6869\n```")

    fake = await ask(cog, "hash", "password")
    embed = fake.response.send_message.await_args.kwargs["embed"]
    assert MD5 in embed.description

    fake = await ask(cog, "jwt", "eyJhbGciOiJub25lIn0.eyJhIjoxfQ.")
    embed = fake.response.send_message.await_args.kwargs["embed"]
    assert '"alg": "none"' in embed.description
    assert '"a": 1' in embed.description
    assert "not checked" in embed.fields[0].value


async def test_a_long_result_comes_as_a_file(cog):
    fake = interaction()
    await cog.encode.callback(cog, fake, "Morse", "0" * 4000)
    sent = fake.response.send_message.await_args.kwargs
    assert len(sent["file"].fp.read()) == 4000 * 6 - 1
