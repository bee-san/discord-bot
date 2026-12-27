"""The answers of /ciphey, /crack and /identify, and of the menus of a message.

Each function builds a reply for finish(). A `step` is the next step that gets a
button below it.
"""

import re
from collections.abc import Sequence
from typing import Any

import discord

from uhb import theme
from uhb.errors import UserError
from uhb.replies import result
from uhb.services.ciphey import Answer, Reading
from uhb.services.cracking import Cracked
from uhb.services.identify import Guess, HashType, Identified
from uhb.services.next_step import SURE, Action, Step

WEAKPASS = "[Weakpass](https://weakpass.com), a public database of cracked hashes"
SIGNATURE = (
    "The signature was not checked, so anyone could have written this token. "
    "Don't trust what it says."
)
# The decoders that only have to read a token. What they give is certain and readable.
TOKENS = ("JWT", "Origin Trial Token")


def _seconds(seconds: float) -> str:
    # A cached answer takes no time worth a number.
    return f"{seconds:.1f} seconds" if seconds >= 0.05 else "less than 0.1 seconds"


def _try_next(*steps: str) -> str:
    return "\n".join(["", "**Try next**", *(f"- {step}" for step in steps)])


def _hashcat(hashes: Sequence[HashType]) -> str | None:
    """How to go on with hashcat, for the likely types of a hash."""
    names: dict[int, str] = {}
    for hash_type in hashes:
        if hash_type.hashcat is not None:
            names.setdefault(hash_type.hashcat, hash_type.name)
    if not names:
        return None
    modes = [f"`-m {mode}` for {name}" for mode, name in names.items()]
    return (
        "Try a word list of your own: `hashcat -m MODE hash.txt words.txt`, "
        f"with {', '.join(modes[:3])}."
    )


def choose(action: Action, count: int, shown: int) -> discord.Embed:
    """Ask which part of a text to go on with."""
    if action is Action.CRACK:
        title, text = "Choose a hash to crack", f"There are {count} hashes in this."
    else:
        title = "Choose what to decode"
        text = f"{count} parts of this could be encoded."
    if count > shown:
        text += f" The menu has the first {shown}."
    return theme.hint(title, text)


def typed_usage(command: str) -> discord.Embed:
    """How to use a typed command, for one without a text."""
    return theme.hint(
        "Nothing to read yet",
        f"Write the text behind it, for example `${command} aGVsbG8gdGhlcmU=`, or reply "
        f"to a message with `${command}`.",
    )


def add_text(reply: dict[str, Any], text: str) -> None:
    """Show which text an answer is about, because the person didn't type it."""
    reply["embed"].insert_field_at(
        0, name="Text", value=theme.code_block(text, limit=300), inline=False
    )


def decoded(answer: Answer) -> dict[str, Any]:
    """The plaintext, or those of the encoded parts of a longer text."""
    found = [part for part in answer.parts if part.path] or [answer]
    text = "\n".join(part.plaintext for part in found)
    if answer.only_crib:
        reply = result("Possible answer", text, code=True, sure=False)
        reply["embed"].description += (
            "\nOnly your crib speaks for this text, and it could be in it by chance. "
            "Check that the text makes sense."
            + _try_next("Use `/ciphey` with a longer `crib`, if you know more of it.")
        )
    else:
        reply = result("Decoded", text, code=True)
    embed = reply["embed"]
    if answer.parts:
        parts = "\n".join(part.text for part in found)
        embed.add_field(
            name="Encoded part", value=theme.code_block(parts, limit=300), inline=False
        )
    path = "\n".join(" → ".join(part.path) for part in found)
    embed.add_field(
        name="Path",
        value=f"{theme.code_block(path, limit=850)}\n"
        f"{'Found' if answer.only_crib else 'Solved'} in {_seconds(answer.seconds)}.",
        inline=False,
    )
    if answer.path and answer.confidence < SURE and not answer.only_crib:
        embed.add_field(
            name="Not certain",
            value=f"Ciphey is {answer.confidence:.0%} sure of this. If it looks wrong, "
            "use `/ciphey` with a `crib`: a word of the right answer.",
            inline=False,
        )
    if answer.is_hash:
        embed.add_field(
            name="Hash",
            value="This is a hash. It can't be decoded any further, only cracked.",
            inline=False,
        )
    if any("JWT" in part.path for part in found):
        embed.add_field(name="Signature", value=SIGNATURE, inline=False)
    return reply


def readable(answer: Answer, crib: str | None, step: Step | None) -> dict[str, Any]:
    if crib:
        reason = "your crib is in it as it is"
    elif answer.kind == "Words":
        reason = "Ciphey reads it as English"
    elif language := re.fullmatch(r"Words \((.+)\)", answer.kind):
        reason = f"Ciphey reads it as {language[1]}"
    else:
        reason = f"Ciphey reads it as {answer.kind}"
    text = f"This text doesn't look encoded: {reason}."
    if step:
        text += _try_next(f"Press Crack to look the hash in it up in {WEAKPASS}.")
    elif not crib:
        text += _try_next(
            "If there is more behind it, use `/ciphey` with a `crib`: a word of the "
            "answer."
        )
    return {"embed": theme.hint("Already readable", text)}


def is_hash(
    hashes: Sequence[HashType], tried: str, step: Step | None
) -> dict[str, Any]:
    """Say that a text is a hash, and how to crack it."""
    names = [h.name for h in hashes]
    text = f"A hash can't be decoded, only guessed. {tried}"
    if names[1:]:
        text += f"\nIt could also be {' or '.join(names[1:3])}."
    if step:
        text += _try_next(f"Press Crack to look it up in {WEAKPASS}.")
    elif advice := _hashcat(hashes):
        text += _try_next(advice)
    return {"embed": theme.hint(f"Looks like a hash: {names[0]}", text)}


def _looks_like(guess: Guess) -> str:
    if guess.kind == "random":
        return "It looks like random or encrypted data. That can't be read without its key."
    return f"It looks like this: {guess.name}."


def add_matches(reply: dict[str, Any], matches: Sequence[Reading]) -> None:
    """Show the texts that have the crib in them, but probably by chance."""
    for number, match in enumerate(matches):
        text = theme.code_block(match.text, limit=550)
        path = theme.code_block(" → ".join(match.path), limit=240)
        remark = (
            "Your crib is in this, but probably by chance. It is only right if it "
            "makes sense as a whole.\n"
        )
        reply["embed"].add_field(
            name="Or this" if number else "Possible answer",
            value=f"{'' if number else remark}{text}\n{path}",
            inline=False,
        )


def _other_crib(answer: Answer, crib: str | None) -> str:
    if answer.matches:
        return "Use a longer `crib`. A few letters are in many texts by chance."
    if crib:
        return "Leave out `crib`, or enter a shorter part of the word."
    return "Use `/ciphey` with a `crib`: a word that must be in the answer."


def _token_without_crib(answer: Answer) -> dict[str, Any]:
    """Show what a token says, though the crib isn't in it."""
    reply = result("Token contents", answer.inside.text, code=True, sure=False)
    embed = reply["embed"]
    embed.description += (
        "\nThis is what the token says. Your crib isn't in it."
        + _try_next("Leave out `crib`, or check its spelling.")
    )
    path = theme.code_block(" → ".join(answer.inside.path), limit=600)
    embed.add_field(name="Path", value=path, inline=False)
    if "JWT" in answer.inside.path:
        embed.add_field(name="Signature", value=SIGNATURE, inline=False)
    return reply


def partly_decoded(
    answer: Answer, crib: str | None, step: Step | None
) -> dict[str, Any]:
    """Show what is inside the layers that are certain, though nobody can read it."""
    if answer.inside.path[-1] in TOKENS:
        return _token_without_crib(answer)
    reply = result("Partly decoded", answer.inside.text, code=True, sure=False)
    steps = [_other_crib(answer, crib)]
    if step:
        steps.insert(0, f"Press Crack to look the hash in it up in {WEAKPASS}.")
    embed = reply["embed"]
    embed.description += (
        "\nThis is what is left without the outer layers. It is still encoded or "
        f"encrypted, and Ciphey couldn't read it in {_seconds(answer.seconds)}."
        + _try_next(*steps)
    )
    layers = theme.code_block(" → ".join(answer.inside.path), limit=600)
    embed.add_field(name="Outer layers", value=layers, inline=False)
    return reply


def not_decoded(answer: Answer, crib: str | None, step: Step | None) -> dict[str, Any]:
    """Say what was tried, why it stopped and what to do next."""
    if answer.status == "timed_out":
        text = (
            f"Ciphey ran out of time after {_seconds(answer.seconds)}, before it had "
            "tried every way to read this text."
        )
    else:
        text = (
            "Ciphey tried the encodings and ciphers it knows, alone and in chains, for "
            f"{_seconds(answer.seconds)}. None of them gives readable text."
        )
    steps = []
    if step:
        text += "\nThere is something in it that looks like a hash."
        steps.append(f"Press Crack to look the hash up in {WEAKPASS}.")
    elif answer.guesses:
        text += f"\n{_looks_like(answer.guesses[0])}"
    steps.append(_other_crib(answer, crib))
    if answer.status == "timed_out":
        steps.append("Try a shorter part of the text.")
    elif answer.guesses and answer.guesses[0].kind == "cipher":
        steps.append("Try a longer text, if there is one. That is easier to solve.")
    else:
        steps.append("Check that nothing is missing from the text.")
    return {"embed": theme.error(text + _try_next(*steps))}


def _name(identified: Identified, best: Guess | None, has_hash: bool) -> str:
    """What a text looks like, in a few words."""
    if best and best.kind == "hash":
        return f"a hash: {best.name}"
    if has_hash:
        return "text with a hash in it"
    if best and best.kind == "random" and identified.inside:
        return "text with a known format in it"
    if best:
        return "random or encrypted data" if best.kind == "random" else best.name
    if identified.formats:
        return identified.formats[0].partition(":")[0]
    return "text"


def _why(
    identified: Identified, best: Guess | None, steps: Sequence[Step], has_hash: bool
) -> str | None:
    """What speaks for the best guess, unless what is inside the text says more."""
    if best is None or has_hash or (best.kind == "random" and identified.inside):
        return None
    if best.kind in ("encoding", "cipher", "random"):
        return f"Why: {'; '.join(best.evidence)}."
    if best.kind == "plaintext" and not steps:
        return "It is readable as it is, so there is nothing to decode."
    return None


def identified_as(
    identified: Identified, steps: Sequence[Step], *, with_buttons: bool = True
) -> dict[str, Any]:
    """Say what a text looks like. A shared answer comes without the buttons."""
    best = identified.guesses[0] if identified.guesses else None
    if best is None and not identified.formats and not identified.inside:
        raise UserError(
            "Nothing that Ciphey, Name-That-Hash or pyWhat knows fits this text. "
            "Check that it is complete."
        )
    actions = [step.action for step in steps]
    can_crack = Action.CRACK in actions
    has_hash = can_crack or identified.has_hash
    why = _why(identified, best, steps, has_hash)
    sections = [why] if why else []
    # Each limit is small enough for all of them to fit into one embed.
    for title, lines in (
        ("Hash types", identified.hashes),
        ("Formats", identified.formats),
        ("Inside this text", identified.inside),
    ):
        if lines:
            text = theme.code_block("\n".join(map(str, lines)), limit=1100)
            sections.append(f"**{title}**\n{text}")
    if with_buttons and can_crack:
        sections.append(f"Press Crack to look the hash up in {WEAKPASS}.")
    if with_buttons and Action.DECODE in actions:
        what = "the encoded part" if has_hash else "it"
        sections.append(f"Press Decode to let Ciphey read {what}.")
    name = _name(identified, best, has_hash)
    return result(f"Looks like {name}", "\n".join(sections))


def cracked(password: Cracked, digest: str, seconds: float) -> dict[str, Any]:
    reply = result(f"Cracked {password.hash_type}", password.plaintext, code=True)
    reply["embed"].add_field(
        name="Path",
        value=f"Looked up `{digest}` in {WEAKPASS}, in {_seconds(seconds)}.",
    )
    return reply


def not_cracked(
    identified: Identified, digest: str | None, step: Step | None
) -> dict[str, Any]:
    """Say why there is no password, and what to do next."""
    best = identified.guesses[0] if identified.guesses else None
    if step:
        looks = (
            best.name if best and best.kind != "plaintext" else "text with a code in it"
        )
        return {
            "embed": theme.hint(
                f"Looks like {looks}",
                (
                    "It is as long as a hash, but Weakpass doesn't know it."
                    if digest
                    else "This isn't a hash, so there is no password to look up."
                )
                + _try_next("Press Decode to let Ciphey read it."),
            )
        }
    advice = _hashcat(identified.hashes)
    if digest:
        return {
            "embed": theme.error(
                f"`{digest}` is not in {WEAKPASS}. Its password isn't a common one, or "
                "it was hashed with a salt."
                + _try_next(
                    "Check that the hash is complete.", *([advice] if advice else [])
                )
            )
        }
    if best and best.kind == "hash":
        tried = "Weakpass only knows MD5, NTLM, SHA-1 and SHA-256."
        return is_hash(identified.hashes or (HashType(best.name),), tried, None)
    looks = f" {_looks_like(best)}" if best else ""
    return {
        "embed": theme.error(
            f"This isn't a hash that can be looked up.{looks}"
            + _try_next(
                "Enter an MD5 or NTLM hash (32 hex digits), SHA-1 (40) or SHA-256 (64).",
                "Check that nothing is missing from it.",
            )
        )
    }
