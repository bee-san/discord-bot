import asyncio
import os
import stat

import pytest

from uhb.config import load_config
from uhb.errors import UserError
from uhb.services import ciphey
from uhb.services.ciphey import Ciphey, Part, read_answer

CHAIN = "NTA3NjYzNzU3MjZjMjA3NjY2MjA2OTcyNjU2YzIwNzM2ZTY2Njc="
MD5 = "5f4dcc3b5aa765d61d8327deb882cf99"
UNKNOWN_MD5 = "a01197800b5fbb9b92c87c07afe9e498"


def step(decoder, key=None):
    return {"decoder": decoder, "key": key}


def test_the_path_names_the_keys():
    path = [
        step("Base64"),
        step("caesar", "13"),
        step("JWT", "{}"),
        step("Hash", "MD5"),
    ]
    fields = {"plaintext": "hi", "confidence": 0.9, "identified_as": "Words"}
    decoded = read_answer({"status": "decoded", "path": path, **fields}, 0.5)
    assert decoded.status == "decoded"
    assert decoded.plaintext == "hi"
    assert decoded.path == (
        "Base64",
        "Caesar (key 13)",
        "JWT",
        "MD5 hash of a common password",
    )


# These run the real Ciphey, Name-That-Hash and pyWhat.


@pytest.fixture
def runner():
    return Ciphey()


@pytest.mark.parametrize("env", [{}, {"UHB_CIPHEY_TIMEOUT": "20"}])
async def test_a_chain(env):
    config = load_config({"DISCORD_TOKEN": "a.b.c", **env})
    runner = Ciphey(
        timeout=config.ciphey_timeout_seconds,
        max_parallel=config.ciphey_max_parallel,
    )
    decoded = await runner.decode(CHAIN)
    assert decoded.plaintext == "Ciphey is very fast"
    assert decoded.path == ("Base64", "Hexadecimal", "Caesar (key 13)")
    assert decoded.seconds > 0


async def test_plain_text(runner):
    answer = await runner.decode("Meet me at the old bridge at midnight")
    assert (answer.status, answer.kind, answer.parts) == ("plain", "Words", ())


async def test_the_encoded_part_of_a_plain_text(runner):
    answer = await runner.decode(f"Can you please decode this: {CHAIN} thanks")
    path = ("Base64", "Hexadecimal", "Caesar (key 13)")
    assert answer.status == "plain"
    assert answer.parts == (Part(CHAIN, "Ciphey is very fast", path),)


async def test_an_unknown_hash(runner):
    answer = await runner.decode(UNKNOWN_MD5)
    assert answer.status != "decoded"
    assert answer.hashes[0].name == "MD5"
    assert answer.guesses[0].kind == "hash"


async def test_a_crib_decides_what_the_answer_is(runner):
    # These are characters with a meaning in a regex, and the capitals differ.
    decoded = await runner.decode("synt{jung? n+o}", "FLAG{what? a+b}")
    assert decoded.plaintext == "flag{what? a+b}"


async def test_identify_a_hash(runner):
    identified = await runner.identify(MD5)
    assert identified.guesses[0].name == "MD5"
    assert str(identified.hashes[0]) == "MD5 (hashcat 0, john raw-md5)"
    assert len(identified.hashes) == 5
    assert identified.formats == ()


async def test_identify_a_flag(runner):
    identified = await runner.identify("THM{hello}")
    assert any("TryHackMe Flag" in name for name in identified.formats)


async def test_identify_an_encoding(runner):
    identified = await runner.identify(
        "VGhlIHF1aWNrIGJyb3duIGZveCBqdW1wcyBvdmVyIHRoZQ=="
    )
    assert identified.guesses[0].name == "Base64"
    assert identified.hashes == identified.formats == ()


async def test_identify_what_is_inside_a_text(runner):
    identified = await runner.identify("ask admin@example.com about 10.2.3.4 please")
    assert identified.inside == (
        "10.2.3.4: Internet Protocol (IP) Address Version 4",
        "admin@example.com: Email Address",
    )


async def test_identify_hashes_inside_a_text(runner):
    bcrypt = "$2a$05$LhayLxezLhK1LhWvKxCyLOj0j1u.Kj0jZ0pEmm134uzrQlFvQJLF6"
    identified = await runner.identify(f"mine is {MD5} and yours is {bcrypt}, right?")
    first, second = identified.inside
    assert first.startswith(f"{MD5}: could be a hash (MD5, ")
    assert "could be a hash (bcrypt, " in second
    assert identified.has_hash
    assert not identified.has_encoded_part


def script(tmp_path, body):
    file = tmp_path / "ciphey"
    file.write_text(f"#!/bin/sh\n{body}\n")
    file.chmod(file.stat().st_mode | stat.S_IXUSR)
    return (str(file),)


async def test_a_hanging_ciphey_is_killed(tmp_path, monkeypatch):
    monkeypatch.setattr(ciphey, "KILL_GRACE_SECONDS", 0)
    pid = tmp_path / "pid"
    runner = Ciphey(script(tmp_path, f"echo $$ > {pid}\nexec sleep 60"), timeout=1)
    assert (await runner.decode("text")).status == "timed_out"
    killed = int(pid.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(killed, 0)


async def test_a_cancelled_search_is_killed(tmp_path):
    pid = tmp_path / "pid"
    command = script(tmp_path, f"echo $$ > {pid}\nexec sleep 60")
    task = asyncio.create_task(Ciphey(command).decode("text"))
    async with asyncio.timeout(10):
        while not (pid.exists() and pid.read_text().strip()):  # noqa: ASYNC110
            await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    killed = int(pid.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(killed, 0)


async def test_ciphey_does_not_get_the_token(tmp_path, monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "secret")
    seen = tmp_path / "env"
    runner = Ciphey(script(tmp_path, f"env > {seen}; exit 1"))
    with pytest.raises(RuntimeError, match="exited with 1"):
        await runner.decode("text")
    assert "PATH=" in seen.read_text()
    assert "DISCORD_TOKEN" not in seen.read_text()


@pytest.mark.parametrize("name", ["ABRT", "KILL"])
async def test_a_text_that_needs_too_much_memory(tmp_path, name):
    runner = Ciphey(script(tmp_path, f"kill -{name} $$"))
    with pytest.raises(UserError, match="too much memory"):
        await runner.decode("text")


async def test_a_slow_identify_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(ciphey, "IDENTIFY_SECONDS", 0.1)
    runner = Ciphey(script(tmp_path, "exec sleep 60"))
    with pytest.raises(UserError, match="too long"):
        await runner.identify("text")


async def test_nobody_waits_forever_for_other_people(tmp_path, monkeypatch):
    monkeypatch.setattr(ciphey, "QUEUE_SECONDS", 0.1)
    runner = Ciphey(script(tmp_path, "exec sleep 60"), max_parallel=1)
    first = asyncio.create_task(runner.decode("text"))
    await asyncio.sleep(0)
    with pytest.raises(UserError, match="Too many people"):
        await runner.decode("text")
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    assert not runner._slots.locked()
