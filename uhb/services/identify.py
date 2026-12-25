"""What a text could be, according to Ciphey, Name-That-Hash and pyWhat."""

import re
from dataclasses import dataclass

from uhb.services.cracking import find_hash

MAX_HASHES = 5
MAX_FORMATS = 5
MAX_INSIDE = 10
# Hashes with a name in front, such as bcrypt's, and hex as long as a hash
_HASH = re.compile(
    r"(?<![\w$])(?:\$[\w.-]{1,20}\$[^\s`'\"<>|]{8,200}(?<![,;:!?)])"
    r"|[0-9a-f]{128}|[0-9a-f]{96}|[0-9a-f]{64}|[0-9a-f]{56}|[0-9a-f]{40}|[0-9a-f]{32})"
    r"(?![0-9a-z])",
    re.IGNORECASE,
)
# How many types a hash inside a text is shown with
MAX_TYPES = 3
# Enough to recognise it. The person has the whole text.
MAX_QUOTE = 40


@dataclass(frozen=True)
class HashType:
    name: str
    hashcat: int | None = None
    john: str | None = None

    @classmethod
    def read(cls, entry: dict) -> "HashType":
        return cls(entry["name"], entry["hashcat"], entry["john"])

    def __str__(self) -> str:
        modes = []
        if self.hashcat is not None:
            modes.append(f"hashcat {self.hashcat}")
        if self.john is not None:
            modes.append(f"john {self.john}")
        return f"{self.name} ({', '.join(modes)})" if modes else self.name


@dataclass(frozen=True)
class Guess:
    # "encoding", "cipher", "hash", "format", "plaintext" or "random"
    kind: str
    name: str
    confidence: float
    evidence: tuple[str, ...] = ()
    # What it decodes to, cut to a line.
    preview: str = ""

    @classmethod
    def read(cls, guess: dict) -> "Guess":
        return cls(
            guess["kind"],
            guess["name"],
            guess["confidence"],
            tuple(guess["evidence"]),
            guess["preview"] or "",
        )


@dataclass(frozen=True)
class Identified:
    # Best first.
    guesses: tuple[Guess, ...] = ()
    hashes: tuple[HashType, ...] = ()
    formats: tuple[str, ...] = ()
    # What a longer text has in it, for example "10.0.0.1: Internet Protocol ..."
    inside: tuple[str, ...] = ()
    # Whether a part of a longer text is encoded, and no hash or key.
    has_encoded_part: bool = False
    # Whether a longer text has a hash in it, also one that can't be looked up.
    has_hash: bool = False


def _describe(pattern: dict) -> str:
    name, description = pattern["name"], pattern["description"]
    return f"{name}: {description}" if description else name


def _unique(lines: list[str], limit: int) -> tuple[str, ...]:
    # Several patterns can share a name. dict.fromkeys keeps the order.
    return tuple(dict.fromkeys(lines))[:limit]


def _stands_alone(matched: str, text: str) -> bool:
    """Whether this is a word of its own, and not cut out of a longer one."""
    return bool(re.search(rf"(?<![\w.@/-]){re.escape(matched)}(?![\w@/+=-])", text))


def _quote(part: str, name: str) -> str:
    if len(part) > MAX_QUOTE:
        part = part[: MAX_QUOTE - 1] + "…"
    return f"{part}: {name}"


def hashes_inside(text: str) -> list[str]:
    """The parts of a longer text that look like hashes."""
    found = dict.fromkeys(match[0] for match in _HASH.finditer(text))
    return [part for part in found if part != text][:MAX_INSIDE]


def read_identified(text: str, answer: dict) -> Identified:
    """Turn the answer of the worker into what the commands need.

    The worker leaves out what it didn't have to look for.
    """
    # What fits the whole text is no part of it.
    parts = [part for part in answer.get("parts", ()) if part["text"] != text]
    encodings = {
        part["text"]: "could be a hash" if find_hash(part["text"]) else part["kind"]
        for part in parts
    }
    hashes = {
        part: f"could be a hash ({', '.join(entry['name'] for entry in types[:MAX_TYPES])})"
        for part, types in answer.get("hashes_inside", {}).items()
        if types
    }
    names: dict[str, list[str]] = {}
    for pattern in answer.get("inside", ()):
        matched = pattern["matched"]
        if matched != text and _stands_alone(matched, text) and not find_hash(matched):
            # Several patterns can fit. The best one comes first.
            names.setdefault(matched, []).append(pattern["name"])
    # A name says more than an encoding does.
    inside = (
        encodings
        | hashes
        | {part: " or ".join(_unique(fits, 2)) for part, fits in names.items()}
    )
    solvable = [
        part
        for part in encodings
        if part not in hashes and part not in names and not find_hash(part)
    ]
    return Identified(
        guesses=tuple(map(Guess.read, answer["guesses"])),
        hashes=tuple(map(HashType.read, answer.get("hashes", [])[:MAX_HASHES])),
        formats=_unique(
            [_describe(entry) for entry in answer.get("formats", ())], MAX_FORMATS
        ),
        inside=_unique([_quote(*entry) for entry in inside.items()], MAX_INSIDE),
        has_encoded_part=bool(solvable),
        has_hash=bool(hashes),
    )
