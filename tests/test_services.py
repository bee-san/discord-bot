import base64
import json

import pytest

from data.revshells import shells
from uhb.errors import UserError
from uhb.services import binaries, cracking, encoding, revshells, tldr
from uhb.services.binaries import Binaries
from uhb.services.cracking import Weakpass
from uhb.services.identify import Guess, hashes_inside, read_identified
from uhb.services.next_step import (
    Action,
    Step,
    clean,
    next_steps,
    step_after_decoding,
)

MD5 = "5f4dcc3b5aa765d61d8327deb882cf99"
BCRYPT = "$2a$05$LhayLxezLhK1LhWvKxCyLOj0j1u.Kj0jZ0pEmm134uzrQlFvQJLF6"


# cracking


@pytest.mark.parametrize(
    "text",
    [
        f" {MD5.upper()} ",
        f"admin:{MD5}",
        f"Administrator:500:aad3b435b51404eeaad3b435b51404ee:{MD5}:::",
        MD5 + "/../x",
    ],
)
async def test_crack(http, text):
    url = cracking.URL.format(hash=MD5)
    http.answers[url] = json.dumps({"type": "md5", "hash": MD5, "pass": "password"})
    cracked = await Weakpass(http).look_up(cracking.find_hash(text))
    assert cracked == cracking.Cracked("password", "MD5")
    assert http.requested == [url]


@pytest.mark.parametrize("text", ["", "hello", MD5[:-1], MD5 + "0", "g" * 32])
def test_other_text_is_not_a_hash(text):
    assert cracking.find_hash(text) is None


async def test_weakpass_is_asked_once(http, monkeypatch):
    weakpass = Weakpass(http)
    assert await weakpass.look_up(MD5) is None
    assert await weakpass.look_up(MD5) is None
    assert len(http.requested) == 1

    monkeypatch.setattr(cracking.time, "monotonic", lambda: float("inf"))
    await weakpass.look_up(MD5)
    assert len(http.requested) == 2


async def test_the_cache_has_a_limit(http, monkeypatch):
    monkeypatch.setattr(cracking, "CACHE_SIZE", 2)
    weakpass = Weakpass(http)
    for digest in ("a", "b", "c", "a"):
        await weakpass.look_up(digest)
    assert len(http.requested) == 4
    assert len(weakpass._cache) == 2


# identify


def test_a_part_of_a_longer_word_is_left_out():
    text = "mail admin@example.com now"
    matches = [("example.com", "Link"), ("admin@example.com", "Email")]
    identified = read_identified(
        text,
        {
            "guesses": [],
            "inside": [{"matched": m, "name": name} for m, name in matches],
            "parts": [{"text": MD5, "kind": "Hexadecimal"}, {"text": text, "kind": ""}],
        },
    )
    assert identified.inside == (f"{MD5}: could be a hash", "admin@example.com: Email")
    # The hash isn't worth decoding.
    assert not identified.has_encoded_part


def test_a_hash_inside_a_text_is_named():
    text = f"mine is {BCRYPT}, yours {MD5}, and {MD5}"
    assert hashes_inside(text) == [BCRYPT, MD5]
    assert hashes_inside(MD5) == hashes_inside(f"{MD5}0 $HOME $5 a$b$c") == []
    types = [{"name": name} for name in ("MD5", "NTLM", "MD4", "Other")]
    identified = read_identified(
        text, {"guesses": [], "hashes_inside": {MD5: types, BCRYPT: []}}
    )
    assert identified.inside == (f"{MD5}: could be a hash (MD5, NTLM, MD4)",)
    assert identified.has_hash


def test_an_encoded_part_that_is_a_known_key():
    text = "key KEY1 and id ID1 and aGk="
    answer = {
        "guesses": [],
        "parts": [{"text": part, "kind": "Base64"} for part in ("KEY1", "aGk=")],
        "inside": [
            {"matched": m, "name": n}
            for m, n in (("KEY1", "Key"), ("ID1", "A"), ("ID1", "B"), ("ID1", "C"))
        ],
    }
    identified = read_identified(text, answer)
    assert identified.inside == ("KEY1: Key", "aGk=: Base64", "ID1: A or B")
    assert identified.has_encoded_part
    del answer["parts"][1]
    assert not read_identified(text, answer).has_encoded_part


# next step


def guess(kind, confidence=0.6, preview=""):
    return Guess(kind, "name", confidence, preview=preview)


def crack(*hashes):
    return Step(Action.CRACK, hashes)


def decode(*texts):
    return Step(Action.DECODE, texts)


@pytest.mark.parametrize(
    ("text", "guesses", "steps"),
    [
        (MD5, [guess("hash")], (crack(MD5),)),
        (f"admin:{MD5}", [guess("random")], (crack(MD5),)),
        (f"{MD5}\n{'a' * 40}\n{MD5}", [], (crack(MD5, "a" * 40),)),
        # 16 letters in hex are as long as an MD5 hash.
        ("61" * 16, [guess("encoding", 0.92)], (decode("61" * 16),)),
        ("aGk=", [guess("encoding")], (decode("aGk="),)),
        ("zzz", [guess("random")], ()),
        ("hello", [guess("plaintext"), guess("cipher")], ()),
        ("hello", [], ()),
    ],
)
def test_the_next_step(text, guesses, steps):
    assert next_steps(text, guesses) == steps


def test_an_encoded_part_can_be_decoded():
    steps = next_steps("see aGk=", [guess("plaintext")], has_encoded_part=True)
    assert steps == (decode("see aGk="),)


def test_a_text_with_a_hash_and_something_encoded_has_two_steps():
    steps = next_steps(
        f"{MD5} aGk=", [], has_encoded_part=True, encoded_parts=[MD5, "aGk="]
    )
    assert steps == (crack(MD5), decode("aGk="))


def test_a_hash_below_an_encoding_can_be_cracked():
    guesses = [guess("encoding", preview=MD5)]
    assert step_after_decoding("NWY0", guesses) == crack(MD5)
    assert step_after_decoding("NWY0", []) is None


@pytest.mark.parametrize("text", [" aGk= ", "`aGk=`", "```aGk=```", "```\naGk=\n```"])
def test_the_code_formatting_is_taken_off(text):
    assert clean(text) == "aGk="


def test_other_backticks_stay():
    assert clean("`a` and `b`") == "`a` and `b`"


@pytest.mark.parametrize("text", ["  ", "``` ```"])
def test_nothing_to_read(text):
    with pytest.raises(UserError, match="Enter some text"):
        clean(text)


# encoding


@pytest.mark.parametrize(
    ("format", "encoded"),
    [
        ("Base64", "SGkg8J+Riw=="),
        ("Hex", "486920f09f918b"),
        ("ROT13", "Uv 👋"),
    ],
)
def test_encode(format, encoded):
    assert encoding.ENCODERS[format]("Hi 👋") == encoded


def test_morse():
    assert encoding.ENCODERS["Morse"]("Hi you!") == ".... .. / -.-- --- ..- -.-.--"
    with pytest.raises(UserError, match="no sign for ~ É"):
        encoding.ENCODERS["Morse"]("é~~")


def test_hash_text():
    lines = encoding.hash_text("password").splitlines()
    assert lines[0] == f"MD5     {MD5}"
    assert [line.split()[0] for line in lines] == ["MD5", "SHA1", "SHA256", "SHA512"]


def token(header, payload):
    parts = (base64.urlsafe_b64encode(part.encode()) for part in (header, payload))
    return ".".join([*(part.decode().rstrip("=") for part in parts), "sig"])


def test_jwt():
    header, payload = encoding.read_jwt(
        "Bearer " + token('{"alg":"HS256"}', '{"name":"Zoë??>"}')
    )
    assert json.loads(header) == {"alg": "HS256"}
    assert '"name": "Zoë??>"' in payload


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("hello", "isn't a JSON Web Token"),
        ("a.b.c.d.e", "encrypted"),
        ("a.b.c", "header of this token can't be read"),
        (token("{}", "nope"), "payload of this token can't be read"),
        (token("{}", "[" * 2900), "payload of this token can't be read"),
        ("é.é.é", "header"),
    ],
)
def test_not_a_jwt(text, message):
    with pytest.raises(UserError, match=message):
        encoding.read_jwt(text)


def test_half_a_surrogate_pair_can_be_sent():
    _, payload = encoding.read_jwt(token("{}", '"\\ud83d"'))
    assert payload.encode()


# binaries

GTFOBINS = {
    "functions": {"shell": {"label": "Shell"}, "file-read": {"label": "File read"}},
    "executables": {
        "vim": {
            "comment": "An editor.",
            "functions": {
                "shell": [
                    {
                        "code": "vim -c ':!/bin/sh'",
                        "comment": "Needs a TTY.",
                        "contexts": {"sudo": None, "unprivileged": None},
                    }
                ],
                "file-read": [{"code": "vim file", "contexts": {"suid": None}}],
            },
        },
        "view": {"alias": "vim"},
        "rview": {"alias": "view"},
        "tar": {"functions": {"shell": [{"code": "tar x", "contexts": {}}]}},
    },
}
LOLBAS = [
    {
        "Name": name,
        "url": f"https://example.com/{name}",
        "Commands": [{"Category": "Download", "Description": "Get", "Command": "go"}],
    }
    for name in ("Certutil.exe", "tar.exe")
]


@pytest.fixture
def lists(http):
    http.answers = {
        binaries.GTFOBINS_URL: json.dumps(GTFOBINS),
        binaries.LOLBAS_URL: json.dumps(LOLBAS),
    }
    return Binaries(http)


async def test_a_unix_binary(lists):
    (vim,) = await lists.find("Vim")
    assert vim.url == "https://gtfobins.org/gtfobins/vim/"
    assert vim.text == (
        "# An editor.\n\n"
        "# Shell (sudo, unprivileged)\n# Needs a TTY.\nvim -c ':!/bin/sh'\n\n"
        "# File read (suid)\nvim file"
    )


async def test_an_alias_of_an_alias(lists):
    (rview,) = await lists.find("rview")
    assert rview.name == "rview"
    assert rview.url.endswith("/vim/")


@pytest.mark.parametrize("name", ["certutil", "CERTUTIL.EXE"])
async def test_a_windows_binary(lists, name):
    (certutil,) = await lists.find(name)
    assert certutil.name == "Certutil.exe"
    assert certutil.text == "# Download: Get\ngo"


async def test_a_binary_in_both_lists(lists):
    assert [b.source for b in await lists.find("tar")] == ["GTFOBins", "LOLBAS"]


async def test_an_unknown_binary_gets_suggestions(lists):
    with pytest.raises(UserError, match="Did you mean certutil"):
        await lists.find("certutl")


async def test_the_lists_are_downloaded_once(lists, http):
    await lists.find("vim")
    await lists.find("tar")
    assert len(http.requested) == 2


async def test_an_old_list_is_kept_when_the_site_is_down(lists, http, monkeypatch):
    await lists.find("vim")
    monkeypatch.setattr(binaries.time, "monotonic", lambda: float("inf"))
    http.answers = dict.fromkeys(http.answers, UserError("down"))
    assert await lists.find("vim")


async def test_no_list_at_all(http):
    http.answers = {binaries.LOLBAS_URL: UserError("down")}
    lists = Binaries(http)
    with pytest.raises(UserError):
        await lists.find("vim")


# tldr


async def test_tldr_tries_the_platforms(http):
    markdown = "# git commit\n\n> Commit.\n\n- All:\n\n`git {{[-a|--all]}} {{file}}`\n"
    http.answers[tldr.RAW_URL.format(page="linux/git-commit")] = markdown
    page = await tldr.find_page(http, "Git  commit")
    assert page.title == "git commit"
    assert page.text == "> Commit.\n\n- All:\n\n`git [-a|--all] <file>`"
    assert page.url.endswith("/linux/git-commit.md")
    assert len(http.requested) == 2


async def test_tldr_without_a_page(http):
    with pytest.raises(UserError, match="no tldr page"):
        await tldr.find_page(http, "nope")


@pytest.mark.parametrize("name", ["../../README", "a/b", "?", " ", ".."])
async def test_tldr_never_leaves_its_folder(http, name):
    with pytest.raises(UserError, match="not the name"):
        await tldr.find_page(http, name)
    assert http.requested == []


# revshells


def test_an_exact_name_is_the_only_result():
    ((name, command),) = revshells.find_shells("bash -I")
    assert name == "Bash -i"
    assert command.startswith("{shell} -i")


def test_part_of_a_name():
    found = revshells.find_shells("python")
    assert len(found) == revshells.MAX_RESULTS
    assert all("Python" in name for name, _ in found)


def test_a_typo():
    assert revshells.find_shells("golnag")[0][0] == "Golang"


@pytest.mark.parametrize("query", ["", "qqqqqqqq"])
def test_no_shell(query):
    with pytest.raises(UserError):
        revshells.find_shells(query)


def test_no_shell_has_leftover_escapes():
    names = [shell["name"] for shell in shells]
    assert len(names) == len(set(names)) == 80
    for command in revshells.COMMANDS.values():
        assert "\\/" not in command
        assert "\\{shell}" not in command
        assert "\\$in" not in command
