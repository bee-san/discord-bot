"""Say what a text could be, with Name-That-Hash and pyWhat."""

import asyncio
import json
from dataclasses import dataclass
from functools import cache

import pywhat
from name_that_hash import runner

from uhb.errors import UserError

MAX_RESULTS = 10


@dataclass(frozen=True)
class Identified:
    hashes: tuple[str, ...]
    others: tuple[str, ...]


@cache
def _identifier() -> pywhat.Identifier:
    return pywhat.Identifier()


def identify_text(text: str) -> Identified:
    text = text.strip()
    if not text:
        raise UserError("There is nothing to identify. Enter a hash or other text.")
    hashes = json.loads(runner.api_return_hashes_as_json([text]))[text]
    regexes = _identifier().identify(text)["Regexes"] or {}
    result = Identified(
        hashes=tuple(_describe_hash(entry) for entry in hashes[:MAX_RESULTS]),
        others=tuple(
            # Several patterns can share a name. dict.fromkeys keeps the order.
            dict.fromkeys(
                _describe_pattern(match["Regex Pattern"])
                for matches in regexes.values()
                for match in matches
            )
        )[:MAX_RESULTS],
    )
    if not result.hashes and not result.others:
        raise UserError(
            "I could not identify this text. If it is encoded, try `/ciphey`."
        )
    return result


async def identify(text: str) -> Identified:
    # The first call compiles the patterns, which takes too long for the event loop.
    return await asyncio.to_thread(identify_text, text)


def _describe_hash(entry: dict) -> str:
    modes = []
    if entry["hashcat"] is not None:
        modes.append(f"hashcat {entry['hashcat']}")
    if entry["john"] is not None:
        modes.append(f"john {entry['john']}")
    return f"{entry['name']} ({', '.join(modes)})" if modes else entry["name"]


def _describe_pattern(pattern: dict) -> str:
    name, description = pattern["Name"], pattern["Description"]
    return f"{name}: {description}" if description else name
