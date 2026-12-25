"""Look a hash up in Weakpass, a public database of cracked hashes."""

import re
import time
from collections import OrderedDict
from dataclasses import dataclass

from uhb.http import HttpClient

URL = "https://weakpass.com/api/v1/search/{hash}.json"

# MD5 and NTLM have 32 digits, SHA-1 has 40 and SHA-256 has 64.
_HASH = re.compile(
    r"(?<![0-9a-z])"
    # Windows dumps have the old LM hash before the NTLM hash. Only the second one
    # is of the whole password.
    r"(?:[0-9a-f]{32}:(?=[0-9a-f]{32}(?![0-9a-z])))?"
    r"([0-9a-f]{64}|[0-9a-f]{40}|[0-9a-f]{32})(?![0-9a-z])",
    re.IGNORECASE,
)

CACHE_SIZE = 1000
# Weakpass allows 8 days for an answer. An unknown hash can be added any time.
FOUND_SECONDS = 24 * 60 * 60
UNKNOWN_SECONDS = 60 * 60


@dataclass(frozen=True)
class Cracked:
    plaintext: str
    hash_type: str


def find_hashes(text: str) -> tuple[str, ...]:
    """The hashes in a text that Weakpass could know."""
    return tuple(dict.fromkeys(match[1].lower() for match in _HASH.finditer(text)))


def find_hash(text: str) -> str | None:
    """The first of find_hashes()."""
    found = _HASH.search(text)
    return found[1].lower() if found else None


class Weakpass:
    def __init__(self, http: HttpClient) -> None:
        self._http = http
        # The answer to a hash, and when to ask again.
        self._cache: OrderedDict[str, tuple[Cracked | None, float]] = OrderedDict()

    async def look_up(self, digest: str) -> Cracked | None:
        """The password behind a hash from find_hash(), or None if it's unknown."""
        if digest in self._cache:
            cracked, expires = self._cache[digest]
            if time.monotonic() < expires:
                return cracked
        answer = await self._http.get_json(URL.format(hash=digest))
        cracked = Cracked(answer["pass"], answer["type"].upper()) if answer else None
        keep = FOUND_SECONDS if cracked else UNKNOWN_SECONDS
        self._cache[digest] = (cracked, time.monotonic() + keep)
        self._cache.move_to_end(digest)
        if len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
        return cracked
