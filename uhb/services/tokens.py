"""Find tokens that a chat or a terminal broke into lines.

These are JSON Web Tokens and Chrome's origin trial tokens. Their layout can be checked
in full, so separate codes on lines of their own are never taken for one. Ciphey has the
same rules, in src/decoders/tokens.rs, and reads what is in them.
"""

import base64
import json
import re
from collections.abc import Iterator
from itertools import islice

# The Base64 characters of an origin trial token before its JSON, and their bytes: a
# version, a signature of 64 bytes and the length of the JSON.
_HEAD_CHARS, _HEAD_BYTES = 92, 69
_MAX_TRIAL_JSON = 4096
# How many places are tried as the start of a JSON Web Token.
_MAX_JWT_STARTS = 64
# Shorter lines weren't broken by a program.
_MIN_LINE = 40

_START = re.compile(r"(?<![\w+/.=-])(?:A|e\s*y\s*J)")
_SIGNATURE = re.compile(r"[\w=-]*", re.ASCII)
# Behind the last line there can be a quote or the end of a sentence.
_NEXT_LINE = re.compile(r"\r?\n([\w=-]+)(?=[\s\"'`|<>()\[\],;:.!?]|$)", re.ASCII)
# The Base64 characters of whole signatures: HMAC, ECDSA and RSA in their usual sizes.
_SIGNATURE_CHARS = {43, 64, 86, 128, 176, 342, 512, 683}
_WORD = re.compile(r"[A-Za-z]?[a-z]*")


def _decode(digits: str) -> bytes:
    digits = digits.rstrip("=").replace("-", "+").replace("_", "/")
    try:
        return base64.b64decode(digits + "=" * (-len(digits) % 4), validate=True)
    except ValueError:
        return b""


def _json_object(data: bytes) -> dict:
    try:
        found = json.loads(data.decode())
    except (ValueError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def _trial_end(text: str, start: int) -> int | None:
    """Where the origin trial token ends that starts at `start`."""

    def digits(count: int) -> list[re.Match]:
        return list(islice(re.compile(r"\S").finditer(text, start), count))

    head = _decode("".join(digit[0] for digit in digits(_HEAD_CHARS)))
    if len(head) != _HEAD_BYTES or head[0] not in (2, 3):
        return None
    length = int.from_bytes(head[-4:], "big")
    if not 2 <= length <= _MAX_TRIAL_JSON:
        return None
    # Rounded up
    count = -(-(_HEAD_BYTES + length) * 4 // 3)
    token = digits(count)
    contents = _json_object(_decode("".join(d[0] for d in token))[_HEAD_BYTES:])
    if len(token) < count or not {"origin", "feature", "expiry"} <= contents.keys():
        return None
    end = token[-1].end()
    return end + len(re.match(r"={0,2}", text[end:])[0])


def _jwt_end(text: str, start: int) -> int | None:
    """Where the JSON Web Token ends that starts at `start`."""
    parts = re.compile(r"([\w=\s-]+)\.([\w=\s-]+)\.", re.ASCII).match(text, start)
    if not parts:
        return None
    header, claims = (
        _json_object(_decode("".join(part.split()))) for part in parts.groups()
    )
    if "alg" not in header or not claims:
        return None
    end = _SIGNATURE.match(text, parts.end()).end()
    line = text.rfind("\n", 0, end) + 1
    signature = end - parts.end()
    while end - max(line, start) >= _MIN_LINE and signature not in _SIGNATURE_CHARS:
        following = _NEXT_LINE.match(text, end)
        if not following or _WORD.fullmatch(following[1]):
            break
        line, end = following.span(1)
        signature += end - line
    return end


def broken_tokens(text: str) -> Iterator[tuple[int, int]]:
    """Where the tokens are that have whitespace in them."""
    end = jwt_starts = 0
    for match in _START.finditer(text):
        start = match.start()
        if start < end:
            continue
        if match[0] == "A":
            found = _trial_end(text, start)
        else:
            jwt_starts += 1
            found = _jwt_end(text, start) if jwt_starts <= _MAX_JWT_STARTS else None
        if found:
            end = found
            if re.search(r"\s", text[start:end]):
                yield start, end
