"""What to do with a text next: the rules behind the buttons."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from uhb.errors import UserError
from uhb.services.cracking import find_hash, find_hashes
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
    # What the action is for: the text, or parts of it such as hashes. If there are
    # several, the person chooses.
    texts: tuple[str, ...]


def clean(text: str) -> str:
    """Take off the spaces and the code formatting around a pasted text."""
    text = text.strip()
    if code := _CODE.fullmatch(text):
        text = code[2].strip()
    if not text:
        raise UserError("There is nothing to read. Enter some text.")
    return text


def next_steps(
    text: str,
    guesses: Sequence[Guess],
    *,
    has_encoded_part: bool = False,
    encoded_parts: Sequence[str] = (),
) -> tuple[Step, ...]:
    """The sensible next steps for a text that Ciphey made these guesses about.

    Without `encoded_parts`, the whole text is decoded.
    """
    parts = tuple(encoded_parts) or (text,)
    best = guesses[0] if guesses else None
    encoded = best is not None and best.kind in ("encoding", "cipher")
    # Hex of a short text is as long as a hash.
    if encoded and best.confidence >= SURE:
        return (Step(Action.DECODE, parts),)
    steps = []
    hashes = find_hashes(text)
    if hashes:
        steps.append(Step(Action.CRACK, hashes))
    if has_encoded_part or (encoded and not hashes):
        no_hashes = tuple(part for part in parts if not find_hash(part))
        steps.append(Step(Action.DECODE, no_hashes or parts))
    return tuple(steps)


def step_after_decoding(text: str, guesses: Sequence[Guess]) -> Step | None:
    """The next step when Ciphey found no plaintext: a hash may be in the way."""
    for place in (text, *(guess.preview for guess in guesses[:1])):
        if hashes := find_hashes(place):
            return Step(Action.CRACK, hashes)
    return None
