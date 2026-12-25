"""The process that reads what people send, started by uhb/services/ciphey.py.

It takes one request as JSON on stdin and prints one answer as JSON. The text in
it is hostile, and a search uses a lot of CPU and memory: a process of its own
can be killed, and has a limit on its memory.

This file is run by its path, so it can't import the rest of the bot.
"""

import contextlib
import json
import sys
from collections.abc import Sequence

import ciphey

# A search of 10 seconds needs up to 450 MB, most of it for a long text.
MAX_MEMORY = 1024**3
# Below this, pyWhat's patterns fit too many texts.
MIN_RARITY = 0.5
# From here on, Ciphey has decoded the text into something readable.
SURE = 0.85
# A first word from this length on may be encoded, with a remark behind it.
LONG_WORD = 20
FIRST_WORD_SECONDS = 3


def decode(text: str, timeout: int, crib: str | None = None) -> dict:
    answer = ciphey.decode(text, timeout_secs=timeout, regex=crib)
    if answer["status"] != "decoded" and not crib:
        answer = decode_first_word(text, timeout) or answer
    if answer.get("parts"):
        return answer
    if answer["status"] != "decoded":
        answer["guesses"] = ciphey.identify(text)["guesses"]
    elif not answer["path"]:
        # It is readable as it is, but a part of it may be encoded.
        spans = ciphey.extract(text, timeout_secs=timeout)["spans"]
        answer["parts"] = [
            {"text": span["text"], "answer": span["decoded"]} for span in spans
        ]
    return answer


def decode_first_word(text: str, timeout: int) -> dict | None:
    """Decode the first word of "zoybkgpeotgfyzeydtgtce is meant to work"."""
    word, rest = (*text.split(maxsplit=1), "", "")[:2]
    if len(word) < LONG_WORD or not ciphey.detect_plaintext(rest)["is_plaintext"]:
        return None
    found = ciphey.decode(word, timeout_secs=min(timeout, FIRST_WORD_SECONDS))
    if found["status"] != "decoded" or not found["path"]:
        return None
    part = {"text": word, "answer": found}
    return {**found, "plaintext": text, "path": [], "parts": [part]}


def identify(text: str, hashes_inside: Sequence[str] = ()) -> dict:
    """`hashes_inside` are the parts of the text that look like hashes."""
    guesses = ciphey.identify(text)["guesses"]
    best = guesses[0] if guesses else None
    if best and best["decoder"] and best["confidence"] >= SURE:
        # Encoded text also looks like some hash or API key, but it isn't one.
        return {"guesses": guesses}

    # These take up to a second to load and to compile their patterns.
    import pywhat
    from name_that_hash import runner

    types = json.loads(runner.api_return_hashes_as_json([text, *hashes_inside]))
    hashes = types.pop(text)
    if best and best["kind"] == "hash":
        return {"guesses": guesses, "hashes": hashes}

    def patterns(**options: object) -> list[dict]:
        regexes = pywhat.Identifier().identify(text, **options)["Regexes"] or {}
        return [
            {
                "matched": match["Matched"],
                "name": match["Regex Pattern"]["Name"],
                "description": match["Regex Pattern"]["Description"],
            }
            for matches in regexes.values()
            for match in matches
        ]

    formats = patterns()
    rare = pywhat.Filter({"MinRarity": MIN_RARITY})
    return {
        "guesses": guesses,
        "hashes": hashes,
        "hashes_inside": types,
        "formats": formats,
        "inside": [] if formats else patterns(boundaryless=rare),
        "parts": [
            {"text": span["text"], "kind": span["kind"]}
            for span in ciphey.extract(text, decode=False)["spans"]
        ],
    }


TASKS = {"decode": decode, "identify": identify}


def limit_memory() -> None:
    # Windows has no such module, and macOS refuses this limit.
    with contextlib.suppress(ImportError, OSError, ValueError):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))


def main() -> None:
    limit_memory()
    request = json.load(sys.stdin)
    answer = TASKS[request.pop("task")](**request)
    json.dump(answer, sys.stdout)


if __name__ == "__main__":
    main()
