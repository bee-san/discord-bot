"""Decode text with the Ciphey command from the `ciphey` package.

Ciphey runs in a process of its own: a search uses a lot of CPU and memory, and a
process can be killed when it takes too long.
"""

import asyncio
import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from uhb.errors import UserError

SEARCH_SECONDS = 10
# Ciphey stops by itself after the search timeout. This is for when it doesn't.
KILL_GRACE_SECONDS = 5
MAX_PARALLEL = 2
RAYON_THREADS = "2"

OUT_OF_TIME = (
    "Ciphey ran out of time before it found an answer. Try a shorter part of the text."
)


@dataclass(frozen=True)
class Decoded:
    plaintext: str
    path: tuple[str, ...]


def find_ciphey() -> str:
    """Prefer the command that belongs to the running Python environment."""
    local = Path(sys.executable).with_name("ciphey")
    command = str(local) if local.is_file() else shutil.which("ciphey")
    if command is None:
        raise RuntimeError("The ciphey command is not installed")
    return command


def parse_answer(output: bytes) -> Decoded:
    """Read the JSON that `ciphey --json` prints."""
    answer = json.loads(output)
    status = answer["status"]
    if status == "timed_out":
        raise UserError(OUT_OF_TIME)
    if status != "decoded":
        raise UserError(
            "Ciphey could not decode this text. Check that nothing is missing from it, "
            "or try `/identify`."
        )

    path = tuple(
        f"{step['decoder']} (key {step['key']})" if step["key"] else step["decoder"]
        for step in answer["path"]
    )
    if not path:
        raise UserError(
            "This already looks like plaintext, so there is nothing to decode."
        )
    return Decoded(answer["plaintext"], path)


class Ciphey:
    def __init__(
        self,
        command: str | None = None,
        *,
        timeout: int = SEARCH_SECONDS,
        max_parallel: int = MAX_PARALLEL,
    ) -> None:
        self._command = command or find_ciphey()
        self._timeout = timeout
        self._kill_after = timeout + KILL_GRACE_SECONDS
        self._slots = asyncio.Semaphore(max_parallel)

    async def decode(self, text: str) -> Decoded:
        async with self._slots:
            return parse_answer(await self._run(text))

    async def _run(self, text: str) -> bytes:
        # The text goes through stdin, because other users of the machine can
        # read the arguments of a process.
        process = await asyncio.create_subprocess_exec(
            self._command,
            "--json",
            "--cracking-timeout",
            str(self._timeout),  # Ciphey only takes whole seconds
            "--file",
            "/dev/stdin",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env={**_environment(), "RAYON_NUM_THREADS": RAYON_THREADS},
        )
        try:
            async with asyncio.timeout(self._kill_after):
                output, _ = await process.communicate(text.encode())
        except TimeoutError as error:
            raise UserError(OUT_OF_TIME) from error
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if not output:
            raise RuntimeError(f"ciphey exited with {process.returncode} and no answer")
        return output


def _environment() -> dict[str, str]:
    """The bot's environment without its secrets."""
    return {name: os.environ[name] for name in ("PATH", "HOME") if name in os.environ}
