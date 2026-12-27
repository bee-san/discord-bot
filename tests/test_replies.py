import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from conftest import check_reply

from uhb import __version__, theme
from uhb.replies import fail, finish, result, start


def fake_interaction(done=False):
    fake = MagicMock(extras={})
    fake.response = SimpleNamespace(is_done=lambda: done, send_message=AsyncMock())
    fake.edit_original_response = AsyncMock()
    fake.followup.send = AsyncMock()
    return fake


def test_short_text_has_no_attachment():
    reply = result("Title", "text")
    assert reply["embed"].description.startswith("text\n")
    assert "file" not in reply


def test_long_text_is_attached_in_full():
    text = "é" * 9000
    reply = result("Title", text, code=True, filename="all.txt", source="s" * 50)
    assert len(reply["embed"].description) <= 4096
    assert reply["file"].filename == "all.txt"
    assert reply["file"].fp.read().decode() == text


@pytest.mark.parametrize("ticks", range(3, 12))
def test_a_code_block_can_not_be_closed_by_its_text(ticks):
    assert theme.code_block(f"a{'`' * ticks}b").count("```") == 2


def test_code_that_can_not_close_the_block_is_not_changed():
    assert "`id` ``x``" in theme.code_block("`id` ``x``")


def test_escaping_does_not_make_the_embed_too_long():
    text = "`" * 3900
    reply = result("Title", text, code=True)
    assert len(reply["embed"].description) <= 4096
    assert reply["file"].fp.read().decode() == text


def test_long_titles_and_errors_fit():
    assert len(result("t" * 500, "text")["embed"].title) == 256
    assert len(theme.error("e" * 9000).description) <= 4096


def test_the_answer_comes_before_the_status_line():
    embed = result("Decoded", "hello", code=True, source="Weakpass")["embed"]
    answer, status = embed.description.split("```\n-# ")
    assert "hello" in answer
    assert status == "ACCESS GRANTED · Source: Weakpass"
    assert embed.colour.value == theme.GREEN
    assert embed.footer.text == f"UHB // ULTIMATE HACKING BOT · v{__version__}"


def test_the_banner_is_ascii_and_has_the_version():
    assert theme.banner().isascii()
    assert __version__ in theme.banner()
    assert "\033" not in theme.banner()
    assert theme.banner(colour=True).startswith("\033[38;2;63;184;232m")


async def test_the_status_turns_into_the_answer():
    fake = fake_interaction()
    await start(fake, theme.DECRYPTING, "Looking.", hidden=True)
    sent = fake.response.send_message.await_args.kwargs
    assert theme.DECRYPTING in sent["embed"].title
    assert sent["ephemeral"] is True

    first, second = result("One", "x" * 5000), result("Two", "2")
    await finish(fake, first, second, hidden=True)
    fake.edit_original_response.assert_awaited_once_with(
        embed=theme.with_website(first["embed"]), attachments=[first["file"]]
    )
    fake.followup.send.assert_awaited_once_with(
        embed=theme.with_website(second["embed"]), ephemeral=True
    )


async def test_an_error_replaces_the_status():
    fake = fake_interaction(done=True)
    await fail(fake, "No.")
    embed = fake.edit_original_response.await_args.kwargs["embed"]
    assert theme.SIGNAL_LOST in embed.title
    assert embed.description == f"No.\n{theme.WEBSITE_LINE}"
    assert embed.colour.value == theme.RED


async def test_an_error_does_not_replace_an_answer():
    fake = fake_interaction(done=True)
    await finish(fake, result("One", "1"), hidden=False)
    await fail(fake, "No.")
    fake.edit_original_response.assert_awaited_once()
    assert fake.followup.send.await_args.kwargs["ephemeral"] is True


# The link to the website


@pytest.mark.parametrize(
    "embed",
    [
        theme.working("t" * 500, "Looking."),
        theme.hint("t" * 500, "x" * 9000),
        theme.error("x" * 9000),
        theme.info("t" * 500, "x" * 9000),
        result("t" * 500, "x" * 9000, source="s" * 50)["embed"],
        result("t" * 500, "`" * 9000, code=True, source="s" * 50)["embed"],
        result("t" * 500, "x" * 9000, code=True, sure=False)["embed"],
    ],
)
def test_the_longest_replies_have_room_for_the_link(embed):
    check_reply({"embed": theme.with_website(embed)})


def test_the_link_comes_after_the_last_field():
    embed = theme.hint("Title", "text").add_field(name="a", value="1")
    embed.add_field(name="b", value="2", inline=False)
    linked = theme.with_website(embed)
    assert linked.description == "text"
    assert [(field.name, field.value, field.inline) for field in linked.fields] == [
        ("a", "1", True),
        ("b", f"2\n{theme.WEBSITE_LINE}", False),
    ]
    # The original stays as it is, so that Share can post it with a link of its own.
    assert theme.WEBSITE not in str(embed.to_dict())


def test_only_the_helpers_send_replies():
    """What goes around uhb/replies.py would have no link."""
    root = Path(__file__).resolve().parent.parent
    senders = {
        file.name
        for file in [*root.glob("cogs/*.py"), *root.glob("uhb/**/*.py")]
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and (
            ast.unparse(node.func).endswith((".send_message", "followup.send"))
            or any(keyword.arg in ("embed", "embeds") for keyword in node.keywords)
        )
    }
    assert senders == {"replies.py"}
