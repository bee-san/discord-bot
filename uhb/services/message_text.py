"""Which part of a chat message is worth decoding."""

import base64
import re
from collections.abc import Iterable

from uhb.services.tokens import broken_tokens

# Shorter ones, such as "lol:)" or "v1.2.3", are too often not encoded.
MIN_PART = 8

# A code block, or inline code. A short first line is the name of a language, which
# Discord hides. It hides a longer one too, but nobody means that.
_CODE = re.compile(
    r"```(?:[\w+\-.#]{1,15}\n+(?=[^`\n]))?(?P<block>.+?)```|(`{1,2})(?P<inline>[^`]+)\2",
    re.DOTALL,
)
_SPOILER = re.compile(r"\|\|(.+?)\|\|", re.DOTALL)
# People, roles, channels, emoji, times and commands, which Discord draws as
# something else.
_MENTION = re.compile(r"<(?:@[!&]?\d+|#\d+|a?:\w+:\d+|t:-?\d+(?::\w)?|/[^:<>\n]+:\d+)>")

# One digit group of hex, binary or decimal numbers, or one sign of Morse code.
_GROUP = r"(?>(?:0x)?[0-9a-fA-F]{1,8}|[.\-–—·•−/|_]{1,10})"  # noqa: RUF001
_TOKEN = re.compile(
    # What the base64 command writes: lines of 76 characters and a shorter one
    r"(?P<lines>^(?:[\w+/]{76}\n)+[\w+/]+={0,2}$)"
    rf"|(?P<groups>(?<!\S)(?:{_GROUP}[\s,]++){{3,}}{_GROUP}(?![^\s,]))"
    # A flag may have spaces in it
    r"|(?P<flag>\w++\{[^{}\n]++\})"
    r"|\S+",
    re.MULTILINE,
)
# Quotes and brackets around a token, and what ends a sentence.
_BEFORE = "\"'“‘([<"  # noqa: RUF001
_AFTER = "\"'”’)]>.,;:!?"  # noqa: RUF001
_FORMATTED = re.compile(r"(\*\*|__|~~)(.+)\1")

# Words, also with a number behind them, plain numbers, and short ones like "2nd".
_WORD = re.compile(r"[A-Za-z]{1,20}\d{0,4}|\d{1,8}|\w{1,3}")


def _unformat(text: str) -> str:
    return _SPOILER.sub(r"\1", _MENTION.sub(" ", text))


def _pieces(message: str) -> list[tuple[str, str]]:
    """The "block", "inline" and "text" parts of a message, in order."""
    pieces = []
    end = 0
    for code in _CODE.finditer(message):
        pieces.append(("text", _unformat(message[end : code.start()])))
        kind = "inline" if code["block"] is None else "block"
        pieces.append((kind, code[kind]))
        end = code.end()
    pieces.append(("text", _unformat(message[end:])))
    return pieces


def plain_text(message: str) -> str:
    """A message without Discord's code formatting, spoilers and mentions."""
    return "".join(text for _, text in _pieces(message)).strip()


def _hides_text(token: str) -> bool:
    """Whether this is Base64 of readable text, even if it looks like a name."""
    token = token.rstrip("=")
    try:
        decoded = base64.b64decode(token + "=" * (-len(token) % 4), validate=True)
    except ValueError:
        return False
    return all(32 <= byte < 127 for byte in decoded)


def _looks_plain(token: str) -> bool:
    """Whether a token is made of words, names and numbers."""
    words = re.findall(r"[^\W_]+", token)
    if not words:
        # A line of dashes is no code, but a Brainfuck program is.
        return len(set(token)) < 3
    is_padded = token.endswith("=") and len(token) % 4 == 0
    if is_padded or (len(token) >= MIN_PART and _hides_text(token)):
        return False
    return all(not word.isascii() or _WORD.fullmatch(word) for word in words)


def _bare(token: str) -> str:
    """A token without the quotes, brackets and formatting around it."""
    if re.search(r"[^\W_]", token):
        token = token.lstrip(_BEFORE).rstrip(_AFTER)
    formatted = _FORMATTED.fullmatch(token)
    return formatted[2] if formatted else token


def _encoded_tokens(text: str) -> Iterable[str]:
    # A long token that was broken into lines is one part, and the rest is read as usual
    rest, end = [], 0
    for start, stop in broken_tokens(text):
        yield "".join(text[start:stop].split())
        rest.append(text[end:start])
        end = stop
    text = "\n".join([*rest, text[end:]])
    for match in _TOKEN.finditer(text):
        token = match[0]
        if match["flag"]:
            # It may be a flag in ROT13. "flag{...}" only says what one looks like.
            encoded = re.search(r"\w{3}", token.partition("{")[2])
        elif match["lines"] or match["groups"]:
            encoded = True
        else:
            token = _bare(token)
            encoded = "://" not in token and not _looks_plain(token)
        if encoded and len(token) >= MIN_PART:
            yield token


def _unique(parts: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(filter(None, map(str.strip, parts))))


def encoded_parts(message: str) -> list[str]:
    """The parts of a message that could be encoded, the best one first.

    These are its code blocks. Without any, they are the tokens that don't look
    like plain words, and without those the whole text. The list is only empty if
    the message is.
    """
    pieces = _pieces(message)
    if blocks := _unique(text for kind, text in pieces if kind == "block"):
        return blocks
    found = []
    for kind, text in pieces:
        if kind == "text":
            found += _encoded_tokens(text)
        elif not all(map(_looks_plain, text.split())):
            found.append(text)
    if found:
        return sorted(_unique(found), key=len, reverse=True)
    # Code can also be a cipher of whole words, or only the name of a command.
    code = [text for kind, text in pieces if kind == "inline"]
    return _unique([*code, plain_text(message)])
