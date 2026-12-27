"""Draw the bot's replies for the README and the website.

    python docs/pictures.py [CHROMIUM]

This runs real commands, with a stand-in for Discord, and draws their embeds in the
colours of Discord's dark theme. It writes those of the website into index.html. With
the path of a Chromium it also takes the pictures of the README and the preview that
chats show for a link to the website. That needs a network connection for /crack.
"""

import asyncio
import html
import itertools
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import discord

DOCS = Path(__file__).resolve().parent
sys.path.insert(0, str(DOCS.parent))

from uhb import theme  # noqa: E402
from uhb.bot import UltimateHackingBot, describe_error  # noqa: E402
from uhb.config import Config  # noqa: E402
from uhb.replies import fail  # noqa: E402

WIDTH = 560
# File name, cog, command and what a person typed.
PICTURES = (
    (
        "ciphey",
        "Crypto",
        "ciphey",
        "5958523059574e724948526f5a534277624746755a585167595851675a474633626977675957356b49474a796157356e49484e7559574e7263773d3d",
    ),
    ("crack", "Crypto", "ciphey", "3941de2b1cfbe343743c5a8b7b45f63a"),
    ("help", "Help", "help", None),
    ("error", "Crypto", "crack", "0123456789abcdef0123456789abcdef"),
    (
        "message",
        "Crypto",
        "identify_message",
        "found 5f4dcc3b5aa765d61d8327deb882cf99 next to aGVsbG8gdGhlcmUgZnJpZW5k",
    ),
)

# What the website shows: a text in two layers, and a message with one part to decode.
LAYERS = PICTURES[0][3]
MESSAGE = (
    "This was under the keyboard: ZmluZCB0aGUgcm9ib3QgYmVoaW5kIHRoZSBsb2Nr Any ideas?"
)

# The classes for the colours of the embeds. style.css has them too.
COLOURS = {
    theme.AMBER: "amber",
    theme.CYAN: "cyan",
    theme.GREEN: "green",
    theme.RED: "red",
    theme.VIOLET: "violet",
}

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Reply</title>
<style>
body { margin: 0; padding: 12px 16px; box-sizing: border-box; width: %dpx;
  background: #313338; color: #dbdee1; font: 15px/1.4 "Noto Sans", "Liberation Sans", sans-serif; }
.embed { background: #2b2d31; border-left: 4px solid; border-radius: 4px;
  padding: 10px 16px 14px 12px; margin: 6px 0; }
.title, .name { font-weight: 600; color: #f2f3f5; }
.title { font-size: 16px; margin-bottom: 6px; }
.name { font-size: 14px; margin-top: 8px; }
.small { font-size: 12px; color: #a3a6ad; }
.footer { font-size: 12px; margin-top: 8px; }
pre, code { background: #1e1f22; border-radius: 4px;
  font: 13px/1.4 "DejaVu Sans Mono", "Liberation Mono", monospace; }
pre { border: 1px solid #232428; padding: 7px; margin: 4px 0; white-space: pre-wrap;
  overflow-wrap: anywhere; }
code { padding: 1px 3px; }
.link { color: #00a8fc; }
.button { display: inline-block; background: #5865f2; color: #fff; font-size: 14px;
  font-weight: 500; border-radius: 8px; padding: 6px 16px; margin: 2px 8px 10px 0; }
.secondary { background: #4e5058; }
%s
</style>%s"""

PREVIEW = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Preview</title>
<style>
@font-face { font-family: Fredoka; src: url(%(docs)s/fredoka.woff2); }
* { box-sizing: border-box; margin: 0; }
body { position: relative; width: 1200px; height: 630px; padding: 56px 64px;
  overflow: hidden; background: #4a30d9; color: #fff; font: 600 40px/1.15 Fredoka; }
h1 { font-size: 104px; line-height: 0.95; }
h1 span { display: block; font-size: 60px; line-height: 1.2; }
.hill { position: absolute; left: 640px; bottom: -190px; width: 900px; height: 340px;
  border-radius: 50%%; background: #6a52f2; }
img { position: absolute; right: 52px; bottom: 74px; width: 400px; }
.box { position: absolute; left: 64px; bottom: 60px; width: 640px; padding: 24px;
  border-radius: 32px; background: #231257; }
code { display: block; padding: 0 8px 20px; font: 32px/1.3 "DejaVu Sans Mono", monospace;
  overflow-wrap: anywhere; }
.plain { padding: 20px 24px; border-radius: 18px; background: #ffd23f; color: #231257;
  font-size: 52px; line-height: 1.1; }
</style>
<h1>Ciphey Bot <span>for Discord</span></h1>
<div class="hill"></div><img src="%(docs)s/lockbot.svg" alt="">
<div class="box"><code>%(text)s</code><div class="plain">%(answer)s</div></div>"""


def markdown(text: str) -> str:
    """The parts of Discord's markdown that the replies use."""
    parts = []
    for number, part in enumerate(re.split(r"```\n(.*?)\n```\n?", text, flags=re.S)):
        part = html.escape(part)
        if number % 2:
            parts.append(f"<pre>{part}</pre>")
            continue
        part = re.sub(r"`([^`]+)`", r"<code>\1</code>", part)
        part = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", part)
        # Not a real link: these are pictures, one of them hidden from screen readers.
        part = re.sub(r"\[(.+?)\]\((.+?)\)", r'<span class="link">\1</span>', part)
        part = re.sub(r"^-# (.*)$", r'<span class="small">\1</span>', part, flags=re.M)
        parts.append(part.replace("\n", "<br>"))
    return "".join(parts)


def draw(embed: discord.Embed, view: discord.ui.View | None) -> str:
    buttons = "".join(
        f'<div class="button {button.style.name}">{html.escape(button.label)}</div>'
        for button in (view.children if view else ())
    )
    fields = "".join(
        f'<div class="name">{html.escape(field.name)}</div>{markdown(field.value)}'
        for field in embed.fields
    )
    return (
        f'<div class="embed {COLOURS[embed.colour.value]}">'
        f'<div class="title">{html.escape(embed.title)}</div>'
        f"{markdown(embed.description)}{fields}"
        f'<div class="footer">{html.escape(embed.footer.text)}</div></div>{buttons}'
    )


# Each command comes from somebody else, or the cooldown would stop the fourth.
PEOPLE = itertools.count(1)


def fake_interaction() -> MagicMock:
    interaction = MagicMock(extras={}, guild_id=1)
    interaction.user.id = next(PEOPLE)
    interaction.response.send_message = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def shown(interaction: MagicMock) -> list[tuple[discord.Embed, discord.ui.View | None]]:
    """The embeds that an interaction showed, in order, with their buttons."""
    calls = (
        interaction.response.send_message.await_args_list
        + interaction.edit_original_response.await_args_list
        + interaction.followup.send.await_args_list
    )
    changes = [call.kwargs for call in calls if "embed" in call.kwargs]
    return [(change["embed"], change.get("view")) for change in changes]


async def replies(
    bot: UltimateHackingBot, cog_name: str, command: str, text: str | None
) -> list[tuple[discord.Embed, discord.ui.View | None]]:
    """Run a command, press the button below its answer, and return all of it.

    The buttons below the answer to a message are left alone.
    """
    interaction = fake_interaction()
    cog = bot.get_cog(cog_name)
    arguments = [] if text is None else [text]
    method = getattr(cog, command)
    try:
        if command.endswith("_message"):
            message = MagicMock(content=text, embeds=[], message_snapshots=[])
            await method(interaction, message)
            return shown(interaction)
        await method.callback(cog, interaction, *arguments)
    except Exception as error:
        await fail(interaction, describe_error(interaction, error))
    answers = shown(interaction)
    if view := answers[-1][1]:
        pressed = fake_interaction()
        await view.children[0].callback(pressed)
        answers += shown(pressed)[-1:]
    return answers


async def drawings(bot: UltimateHackingBot) -> dict[str, str]:
    """What index.html has between its "drawn" comments."""
    working, decoded = await replies(bot, "Crypto", "ciphey", LAYERS)
    *_, menu = await replies(bot, "Crypto", "decode_message", MESSAGE)
    return {
        "text": f"<code>{LAYERS}</code>",
        "working": draw(*working),
        "decoded": draw(*decoded),
        "message": f"<p>{html.escape(MESSAGE)}</p>",
        "menu": draw(*menu),
    }


def write_into(page: str, parts: dict[str, str]) -> str:
    """Put each drawing between its two comments."""
    for name, part in parts.items():
        page, count = re.subn(
            f"(<!-- drawn: {name} -->).*?(<!-- end -->)",
            lambda found, part=part: f"{found[1]}{part}{found[2]}",
            page,
            flags=re.S,
        )
        if count != 1:
            raise ValueError(f"index.html has {count} places for {name}")
    return page


def screenshot(chromium: str, page: str, target: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder, "page.html")
        script = "<script>document.title = document.body.offsetHeight</script>"
        source.write_text(page + script, encoding="utf-8")
        command = [chromium, "--headless", "--hide-scrollbars", "--no-sandbox"]
        # The preview uses the font next to this file.
        command.append("--allow-file-access-from-files")
        # The first run measures the page, the second one takes the picture.
        dom = subprocess.run(
            [*command, "--dump-dom", f"--window-size={WIDTH},2000", source.as_uri()],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        height = re.search(r"<title>(\d+)</title>", dom)[1]
        width = re.search(r"width: (\d+)px", page)[1]
        size = f"--window-size={width},{height}"
        subprocess.run(
            [*command, f"--screenshot={target}", size, source.as_uri()], check=True
        )


async def main(chromium: str | None = None) -> None:
    bot = UltimateHackingBot(Config(token="not.a.token"))
    bot.tree.sync = AsyncMock(return_value=[])
    async with bot:
        await bot.setup_hook()
        index = DOCS / "index.html"
        page = write_into(index.read_text(encoding="utf-8"), await drawings(bot))
        index.write_text(page, encoding="utf-8")
        if chromium is None:
            return

        text = "aGVsbG8gdGhlcmUgZnJpZW5k"
        embed, _ = (await replies(bot, "Crypto", "ciphey", text))[-1]
        answer = re.search(r"```\n(.*?)\n```", embed.description)[1]
        page = PREVIEW % {"docs": DOCS.as_uri(), "text": text, "answer": answer}
        await asyncio.to_thread(screenshot, chromium, page, DOCS / "preview.png")

        colours = "\n".join(
            f".{name} {{ border-color: #{value:06x}; }}"
            for value, name in COLOURS.items()
        )
        for name, *command in PICTURES:
            answers = await replies(bot, *command)
            # The answer replaces the status. One picture shows both, and another
            # one has a button and what it leads to.
            count = {"ciphey": 2, "crack": 2}.get(name, 1)
            drawn = "".join(draw(*answer) for answer in answers[-count:])
            page = PAGE % (WIDTH, colours, drawn)
            await asyncio.to_thread(screenshot, chromium, page, DOCS / f"{name}.png")


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
