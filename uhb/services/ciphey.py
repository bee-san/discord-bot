"""Decode and identify text with Ciphey, in a process that can be killed.

uhb/services/worker.py is the other end of that process.
"""

import asyncio
import json
import os
import re
import signal
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from uhb.errors import UserError
from uhb.services.identify import (
    Guess,
    HashType,
    Identified,
    hashes_inside,
    read_identified,
)

SEARCH_SECONDS = 10
IDENTIFY_SECONDS = 10
# Ciphey stops by itself after the search timeout, and the worker may then look at
# the first word for up to 3 seconds. This is for when they don't stop.
KILL_GRACE_SECONDS = 8
# How long to wait for the searches of other people.
QUEUE_SECONDS = 30
MAX_PARALLEL = 2
RAYON_THREADS = "2"

# -I keeps this folder out of the import path: ciphey.py would hide the package.
WORKER = (sys.executable, "-I", str(Path(__file__).with_name("worker.py")))

# Ciphey writes most names as people do, but not these.
_NAMES = {
    "a1z26": "A1Z26",
    "atbash": "Atbash",
    "caesar": "Caesar",
    "railfence": "Rail fence",
    "rot18": "ROT18",
    "rot47": "ROT47",
    "simplesubstitution": "Simple substitution",
}


@dataclass(frozen=True)
class Part:
    """An encoded part of a longer text. Without a path, it wasn't solved."""

    text: str
    plaintext: str = ""
    path: tuple[str, ...] = ()


@dataclass(frozen=True)
class Reading:
    """A text that Ciphey came to, but can't read."""

    text: str
    path: tuple[str, ...]


@dataclass(frozen=True)
class Answer:
    # "plain" is a text that can be read without decoding it.
    status: Literal["decoded", "plain", "not_found", "timed_out"]
    seconds: float
    plaintext: str = ""
    path: tuple[str, ...] = ()
    confidence: float = 0.0
    # Whether nothing but the crib speaks for the plaintext.
    only_crib: bool = False
    # What the plaintext is, for example "Words" or "UUID".
    kind: str = ""
    # The encoded parts of a plain text.
    parts: tuple[Part, ...] = ()
    # What the text could be, best first, if there is no plaintext.
    hashes: tuple[HashType, ...] = ()
    guesses: tuple[Guess, ...] = ()
    # What is inside the layers that are certain, if there is no plaintext.
    inside: Reading | None = None
    # Texts that have the crib in them, but probably by chance.
    matches: tuple[Reading, ...] = ()

    @property
    def is_hash(self) -> bool:
        """Whether the plaintext is a hash that Ciphey found behind encodings."""
        return self.kind.startswith("Hash with ")


def _step(step: dict) -> str:
    # The steps to a text that isn't the plaintext have no key instead of None.
    name, key = step["decoder"], step.get("key")
    if name == "Hash":
        return f"{key} hash of a common password"
    name = _NAMES.get(name, name)
    # The "key" of a JWT is its header.
    if key is None or name == "JWT":
        return name
    # Discord takes characters such as * for formatting, and Ciphey can repair Base85.
    if key.startswith("lost characters"):
        return f"{name} ({key})"
    return f"{name} (key {key})"


def _path(answer: dict) -> tuple[str, ...]:
    return tuple(_step(step) for step in answer["path"])


def _reading(found: dict) -> Reading:
    text = found["text"] + ("…" if found.get("truncated") else "")
    return Reading(text, _path(found))


def read_answer(answer: dict, seconds: float) -> Answer:
    """Turn the answer of the worker into what the commands need."""
    status = answer["status"]
    if status != "decoded":
        return Answer(
            status,
            seconds,
            hashes=tuple(map(HashType.read, answer.get("hash_candidates", ()))),
            guesses=tuple(map(Guess.read, answer["guesses"])),
            inside=_reading(layers) if (layers := answer.get("outer_layers")) else None,
            matches=tuple(
                _reading(miss)
                for miss in answer.get("near_misses", ())
                if miss.get("matches_crib")
            ),
        )
    path = _path(answer)
    return Answer(
        "decoded" if path else "plain",
        seconds,
        plaintext=answer["plaintext"],
        path=path,
        confidence=answer["confidence"],
        only_crib=answer.get("only_crib", False),
        kind=answer["identified_as"] or "",
        parts=tuple(
            Part(part["text"], part["answer"]["plaintext"] or "", _path(part["answer"]))
            for part in answer.get("parts", ())
        ),
    )


def crib_pattern(crib: str) -> str:
    """A regex for Ciphey that finds these words, in capitals or not."""
    return f"(?i){re.escape(crib)}"


class Ciphey:
    def __init__(
        self,
        command: Sequence[str] = WORKER,
        *,
        timeout: int = SEARCH_SECONDS,
        max_parallel: int = MAX_PARALLEL,
    ) -> None:
        self._command = command
        self._timeout = timeout  # Ciphey only takes whole seconds
        self._slots = asyncio.Semaphore(max_parallel)

    async def decode(self, text: str, crib: str | None = None) -> Answer:
        """Search for the plaintext. `crib` is something that is in it."""
        request = {"task": "decode", "text": text, "timeout": self._timeout}
        if crib:
            request["crib"] = crib_pattern(crib)
        try:
            answer, seconds = await self._run(
                request, self._timeout + KILL_GRACE_SECONDS
            )
        except TimeoutError:
            return Answer("timed_out", self._timeout)
        return read_answer(answer, seconds)

    async def identify(self, text: str) -> Identified:
        """Say what a text could be, without searching for its plaintext."""
        try:
            answer, _ = await self._run(
                {
                    "task": "identify",
                    "text": text,
                    "hashes_inside": hashes_inside(text),
                },
                IDENTIFY_SECONDS,
            )
        except TimeoutError as error:
            raise UserError(
                "It took too long to find out what this is. Try a shorter part of it."
            ) from error
        return read_identified(text, answer)

    async def _run(self, request: dict, kill_after: float) -> tuple[dict, float]:
        try:
            async with asyncio.timeout(QUEUE_SECONDS):
                await self._slots.acquire()
        except TimeoutError as error:
            raise UserError(
                "Too many people are decoding something. Try again in a minute."
            ) from error
        try:
            started = time.monotonic()
            answer = await self._ask_worker(request, kill_after)
            return answer, time.monotonic() - started
        finally:
            self._slots.release()

    async def _ask_worker(self, request: dict, kill_after: float) -> dict:
        # The text goes through stdin, because other users of the machine can
        # read the arguments of a process.
        process = await asyncio.create_subprocess_exec(
            *self._command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env={**_environment(), "RAYON_NUM_THREADS": RAYON_THREADS},
        )
        try:
            async with asyncio.timeout(kill_after):
                output, _ = await process.communicate(json.dumps(request).encode())
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode in (-signal.SIGABRT, -signal.SIGKILL):
            # Rust ends the process with SIGABRT when it can't get more memory. The
            # kernel uses SIGKILL when the container is at its limit.
            raise UserError(
                "This text needs too much memory to decode. Try a shorter part of it."
            )
        if process.returncode != 0:
            raise RuntimeError(f"The Ciphey worker exited with {process.returncode}")
        return json.loads(output)


def _environment() -> dict[str, str]:
    """The bot's environment without its secrets."""
    return {name: os.environ[name] for name in ("PATH", "HOME") if name in os.environ}
