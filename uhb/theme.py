"""The look of the bot: colours, status lines, embeds and the start banner."""

import re

import discord

from uhb import __version__

# The pictures in assets/ use the same colours on #0b0f14.
CYAN = 0x00F0FF
MAGENTA = 0xFF2BD6
GREEN = 0x39FF14
AMBER = 0xFFB000
RED = 0xFF3355

JACKING_IN = "JACKING IN…"
DECRYPTING = "DECRYPTING…"
ACCESS_GRANTED = "ACCESS GRANTED"
SIGNAL_LOST = "SIGNAL LOST"

FOOTER = f"UHB // ULTIMATE HACKING BOT · v{__version__}"

# Discord's limits are 256 characters for a title, 4096 for a description and
# 1024 for a field. The rest is room for the code block, the status line and the
# note about an attachment.
MAX_TITLE = 256
MAX_TEXT = 3900
MAX_FIELD = 1000

_BANNER = r"""
  _   _ _   _ ____
 | | | | | | | __ )
 | | | | |_| |  _ \    ULTIMATE HACKING BOT
 | |_| |  _  | |_) |   v{version}
  \___/|_| |_|____/
"""


def banner(*, colour: bool = False) -> str:
    """The text printed at start. It is plain ASCII, so any terminal shows it."""
    text = _BANNER.strip("\n").format(version=__version__)
    if not colour:
        return text
    red, green, blue = discord.Colour(CYAN).to_rgb()
    return f"\033[38;2;{red};{green};{blue}m{text}\033[0m"


def escape_code(text: str) -> str:
    """Split runs of backticks, which would close the code block around them."""
    return re.sub("`{3,}", lambda run: "\u200b".join(run[0]), text)


def code_block(text: str, *, limit: int = MAX_TEXT) -> str:
    """Put text in a code block that it can't break out of."""
    text = escape_code(text)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return f"```\n{text}\n```"


def _embed(glyph: str, title: str, text: str, colour: int) -> discord.Embed:
    # The glyphs are not emoji: Discord would draw those in colours of its own.
    embed = discord.Embed(
        title=f"{glyph} {title}"[:MAX_TITLE], description=text, colour=colour
    )
    return embed.set_footer(text=FOOTER)


def working(status: str, text: str) -> discord.Embed:
    """What a command shows until it has an answer."""
    return _embed("◇", status, text, AMBER)


def answer(title: str, text: str, *, source: str | None = None) -> discord.Embed:
    """An answer: the text first, and the status in small print below it."""
    status = f"-# {ACCESS_GRANTED}"
    if source:
        status += f" · Source: {source}"
    return _embed("◈", title, f"{text}\n{status}", GREEN)


def error(text: str) -> discord.Embed:
    return _embed("✕", SIGNAL_LOST, text[:MAX_TEXT], RED)


def info(title: str, text: str) -> discord.Embed:
    """Something about the bot itself, such as /help."""
    return _embed("▣", title, text[:MAX_TEXT], MAGENTA)
