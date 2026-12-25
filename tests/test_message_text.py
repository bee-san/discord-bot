import time

import pytest

from uhb.services.message_text import encoded_parts, plain_text

BASE64 = "aGVsbG8gdGhlcmU="
MD5 = "5f4dcc3b5aa765d61d8327deb882cf99"


@pytest.mark.parametrize(
    ("message", "parts"),
    [
        # Code blocks come before everything else.
        (f"```{BASE64}```", [BASE64]),
        (f"see {MD5}\n```py\nprint(1)\n```", ["print(1)"]),
        ("```\nab\n``` and ```cd```\n```ab```", ["ab", "cd"]),
        ("```aGk```", ["aGk"]),
        (f"```{MD5}\nb```", [f"{MD5}\nb"]),
        # Then the tokens that aren't words, the longest one first.
        (f"what is {BASE64}?", [BASE64]),
        (f"({BASE64}), **{MD5}**", [MD5, BASE64]),
        (f"{BASE64} again: {BASE64}", [BASE64]),
        (f"||{BASE64}||", [BASE64]),
        (f"use `base64 -d` on `{BASE64}`", [BASE64]),
        ("try `aGk=`", ["aGk="]),
        ("SGVsbGhh looks like a name", ["SGVsbGhh"]),
        ("a flag: synt{guvf vf bar}.", ["synt{guvf vf bar}"]),
        ("run ++++++++[>++++<-]>.", ["++++++++[>++++<-]>."]),
        # Groups belong together.
        ("my secret: 68 65 6c 6c 6f thanks", ["68 65 6c 6c 6f"]),
        ("so: 104,101,108,108,111", ["104,101,108,108,111"]),
        ("01101000 01100101\n01101100 01101100 ok", ["01101000 01100101\n01101100 01101100"]),
        (".... . .-.. .-.. --- / - ....", [".... . .-.. .-.. --- / - ...."]),
        (f"look\n{'aGk1' * 19}\n{'aGk1' * 19}\naGk=\nok", [f"{'aGk1' * 19}\n{'aGk1' * 19}\naGk="]),
        # Then the whole text.
        ("uryyb gurer <@123456>", ["uryyb gurer"]),
        ("aGk= please", ["aGk= please"]),
        ("solve `uryyb gurer`", ["uryyb gurer", "solve uryyb gurer"]),
        ("", []),
        ("<:hi:123> <@!1> <#2> ``` ```", []),
    ],
)  # fmt: skip
def test_the_part_worth_decoding(message, parts):
    assert encoded_parts(message) == parts


@pytest.mark.parametrize(
    "message",
    [
        "JavaScript and GitHubActions on x86_64, python3 or CVE-2024-12345",
        "mail bob@example.com or 192.168.100.200, meeting 25 12 2026 at 10:30",
        f"https://example.com/?q={BASE64} is a link",
        "the format is flag{...}",
        "-" * 50,
        "¯\\_(ツ)_/¯ これは日本語のとても長い文章ですがただの文章です",
    ],
)
def test_words_are_not_worth_decoding(message):
    assert encoded_parts(message) == [message]


def test_the_plain_text_has_no_formatting():
    message = "<@1> ||a|| `b` ```py\nc``` <t:1:R>"
    assert plain_text(message) == "a b c"
    # In code, the same signs are part of the text.
    assert plain_text("`||a|| <@1>`") == "||a|| <@1>"


@pytest.mark.parametrize(
    "piece",
    ["`", "`a", "```a", "``` \n", "|", "||a", "a{", "<@1", "</a", "ab ", ".", "a,,", "**", "_", "="],
)  # fmt: skip
def test_a_long_message_is_read_at_once(piece):

    started = time.perf_counter()
    encoded_parts((piece * 10_000)[:10_000] + "!")
    assert time.perf_counter() - started < 1
