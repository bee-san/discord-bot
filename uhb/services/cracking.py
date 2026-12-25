"""Look a hash up in Weakpass, a public database of cracked hashes."""

import re
from dataclasses import dataclass

from uhb.errors import UserError
from uhb.http import HttpClient

URL = "https://weakpass.com/api/v1/search/{hash}.json"

# MD5 and NTLM have 32 digits, SHA-1 has 40 and SHA-256 has 64.
_SUPPORTED = re.compile(r"(?:[0-9a-f]{32}|[0-9a-f]{40}|[0-9a-f]{64})")


@dataclass(frozen=True)
class Cracked:
    plaintext: str
    hash_type: str


async def crack(http: HttpClient, text: str) -> Cracked:
    digest = text.strip().lower()
    if not _SUPPORTED.fullmatch(digest):
        raise UserError(
            "I can only look up MD5, NTLM, SHA-1 and SHA-256 hashes, written in hex. "
            "`/identify` can say what this is."
        )
    answer = await http.get_json(URL.format(hash=digest))
    if answer is None:
        raise UserError(
            "This hash is not in the database of Weakpass. Check that it is complete, "
            "or try hashcat with a word list."
        )
    return Cracked(plaintext=answer["pass"], hash_type=answer["type"].upper())
