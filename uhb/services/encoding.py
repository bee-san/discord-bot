"""Encode text, hash it, and take a JSON Web Token apart."""

import base64
import codecs
import hashlib
import json

from uhb.errors import UserError

HASHES = ("md5", "sha1", "sha256", "sha512")

_MORSE = dict(
    zip(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,?'!/()&:;=+-_\"$@",
        (
            ".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- "
            ".-. ... - ..- ...- .-- -..- -.-- --.. ----- .---- ..--- ...-- ....- "
            "..... -.... --... ---.. ----. .-.-.- --..-- ..--.. .----. -.-.-- -..-. "
            "-.--. -.--.- .-... ---... -.-.-. -...- .-.-. -....- ..--.- .-..-. "
            "...-..- .--.-."
        ).split(),
        strict=True,
    )
)


def _morse(text: str) -> str:
    words = text.upper().split()
    unknown = sorted({sign for word in words for sign in word if sign not in _MORSE})
    if unknown:
        raise UserError(
            f"Morse code has no sign for {' '.join(unknown[:10])}. Leave that out, "
            "or choose another format."
        )
    return " / ".join(" ".join(_MORSE[sign] for sign in word) for word in words)


ENCODERS = {
    "Base64": lambda text: base64.b64encode(text.encode()).decode(),
    "Hex": lambda text: text.encode().hex(),
    "ROT13": lambda text: codecs.encode(text, "rot13"),
    "Morse": _morse,
}


def hash_text(text: str) -> str:
    """The text's hashes, one in a line."""
    data = text.encode()
    return "\n".join(
        f"{name.upper():<6}  {hashlib.new(name, data, usedforsecurity=False).hexdigest()}"
        for name in HASHES
    )


def _jwt_part(part: str, name: str) -> str:
    try:
        # Tokens leave the padding out, but Python wants it.
        part = part.rstrip("=")
        part += "=" * (-len(part) % 4)
        data = base64.b64decode(part, altchars=b"-_", validate=True)
        value = json.loads(data)
        text = json.dumps(value, indent=2, ensure_ascii=False)
    except (ValueError, RecursionError) as error:
        raise UserError(
            f"The {name} of this token can't be read. Check that the token is complete."
        ) from error
    # JSON can hold half of a surrogate pair, which can't be sent.
    return text.encode(errors="replace").decode()


def read_jwt(token: str) -> tuple[str, str]:
    """The header and the payload of a token."""
    parts = token.strip().removeprefix("Bearer ").strip().split(".")
    if len(parts) == 5:
        raise UserError(
            "This token is encrypted (JWE), so it can't be read without its key."
        )
    if len(parts) != 3:
        raise UserError(
            "This isn't a JSON Web Token. One has three parts with dots between them, "
            "and starts with `eyJ`. To find out what this is, use `/identify`."
        )
    return _jwt_part(parts[0], "header"), _jwt_part(parts[1], "payload")
