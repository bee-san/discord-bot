"""What to do with a text next: the rules behind the buttons."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from uhb.errors import UserError
from uhb.services.cracking import find_hash
from uhb.services.identify import Guess

# From here on, Ciphey has decoded the text into something readable.
SURE = 0.85

_CODE = re.compile(r"(`{1,3})([^`]+)\1")


class Action(Enum):
    DECODE = "Decode"
    CRACK = "Crack"


@dataclass(frozen=True)
class Step:
    action: Action
    # What the action is for: the text, or the hash in it.
    text: str


def clean(text: str) -> str:
    """Take off the spaces and the code formatting around a pasted text."""
    text = text.strip()
    if code := _CODE.fullmatch(text):
        text = code[2].strip()
    if not text:
        raise UserError("There is nothing to read. Enter some text.")
    return text


def next_step(
    text: str, guesses: Sequence[Guess], *, has_encoded_part: bool = False
) -> Step | None:
    """The sensible next step for a text that Ciphey made these guesses about."""
    best = guesses[0] if guesses else None
    encoded = best is not None and best.kind in ("encoding", "cipher")
    # Hex of a short text is as long as a hash.
    if encoded and best.confidence >= SURE:
        return Step(Action.DECODE, text)
    if digest := find_hash(text):
        return Step(Action.CRACK, digest)
    if encoded or has_encoded_part:
        return Step(Action.DECODE, text)
    return None


def step_after_decoding(text: str, guesses: Sequence[Guess]) -> Step | None:
    """The next step when Ciphey found no plaintext: a hash may be in the way."""
    for place in (text, *(guess.preview for guess in guesses[:1])):
        if digest := find_hash(place):
            return Step(Action.CRACK, digest)
    return None
