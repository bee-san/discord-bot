import json

import pytest

from data.revshells import shells
from uhb.errors import UserError
from uhb.services import binaries, cracking, identify, revshells, tldr
from uhb.services.binaries import Binaries

MD5 = "5f4dcc3b5aa765d61d8327deb882cf99"


# cracking


async def test_crack(http):
    http.answers[cracking.URL.format(hash=MD5)] = json.dumps(
        {"type": "md5", "hash": MD5, "pass": "password"}
    )
    cracked = await cracking.crack(http, f" {MD5.upper()} ")
    assert cracked.plaintext == "password"
    assert cracked.hash_type == "MD5"


async def test_an_unknown_hash(http):
    with pytest.raises(UserError, match="not in the database"):
        await cracking.crack(http, MD5)


@pytest.mark.parametrize("text", ["", "hello", MD5[:-1], MD5 + "/../x", "g" * 32])
async def test_other_text_is_never_sent(http, text):
    with pytest.raises(UserError, match="only look up"):
        await cracking.crack(http, text)
    assert http.requested == []


# identify


async def test_identify_a_hash():
    identified = await identify.identify(MD5)
    assert identified.hashes[0] == "MD5 (hashcat 0, john raw-md5)"
    assert len(identified.hashes) <= identify.MAX_RESULTS


async def test_identify_a_flag():
    identified = await identify.identify("THM{hello}")
    assert any("TryHackMe Flag" in name for name in identified.others)


@pytest.mark.parametrize("text", ["zzz nope", "   "])
async def test_nothing_to_identify(text):
    with pytest.raises(UserError):
        await identify.identify(text)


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
