import asyncio
import json
import os
import stat

import pytest

from uhb.config import load_config
from uhb.errors import UserError
from uhb.services import ciphey
from uhb.services.ciphey import Ciphey, parse_answer


def answer(**fields):
    base = {"status": "decoded", "plaintext": "hi", "path": []}
    return json.dumps(base | fields).encode()


def test_the_path_names_the_keys():
    decoded = parse_answer(
        answer(
            path=[
                {"decoder": "Base64", "key": None},
                {"decoder": "caesar", "key": "13"},
            ]
        )
    )
    assert decoded.plaintext == "hi"
    assert decoded.path == ("Base64", "caesar (key 13)")


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"status": "not_found"}, "could not decode"),
        ({"status": "timed_out"}, "ran out of time"),
        ({}, "already looks like plaintext"),
    ],
)
def test_no_answer(fields, message):
    output = answer(**fields)
    with pytest.raises(UserError, match=message):
        parse_answer(output)


async def test_the_real_ciphey():
    decoded = await Ciphey().decode(
        "NTA3NjYzNzU3MjZjMjA3NjY2MjA2OTcyNjU2YzIwNzM2ZTY2Njc="
    )
    assert decoded.plaintext == "Ciphey is very fast"
    assert decoded.path == ("Base64", "Hexadecimal", "caesar (key 13)")


@pytest.mark.parametrize("env", [{}, {"UHB_CIPHEY_TIMEOUT": "20"}])
async def test_the_real_ciphey_takes_the_settings(env):
    config = load_config({"DISCORD_TOKEN": "a.b.c", **env})
    runner = Ciphey(
        timeout=config.ciphey_timeout_seconds,
        max_parallel=config.ciphey_max_parallel,
    )
    decoded = await runner.decode(
        "NTA3NjYzNzU3MjZjMjA3NjY2MjA2OTcyNjU2YzIwNzM2ZTY2Njc="
    )
    assert decoded.plaintext == "Ciphey is very fast"


def script(tmp_path, body):
    file = tmp_path / "ciphey"
    file.write_text(f"#!/bin/sh\n{body}\n")
    file.chmod(file.stat().st_mode | stat.S_IXUSR)
    return str(file)


async def test_a_hanging_ciphey_is_killed(tmp_path, monkeypatch):
    monkeypatch.setattr(ciphey, "KILL_GRACE_SECONDS", 0)
    pid = tmp_path / "pid"
    runner = Ciphey(script(tmp_path, f"echo $$ > {pid}\nexec sleep 60"), timeout=1)
    with pytest.raises(UserError, match="ran out of time"):
        await runner.decode("text")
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
    runner = Ciphey(script(tmp_path, f"env > {seen}"))
    with pytest.raises(RuntimeError, match="no answer"):
        await runner.decode("text")
    assert "PATH=" in seen.read_text()
    assert "DISCORD_TOKEN" not in seen.read_text()
