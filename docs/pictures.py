"""Draw the pictures of the bot's replies for the README.

    python docs/pictures.py CHROMIUM

This runs real commands, with a stand-in for Discord, and draws their embeds
with Chromium in the colours of Discord's dark theme. It needs a network
connection for /crack.
"""

import asyncio
import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import discord

DOCS = Path(__file__).resolve().parent
sys.path.insert(0, str(DOCS.parent))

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
    ("crack", "Crypto", "crack", "5f4dcc3b5aa765d61d8327deb882cf99"),
    ("help", "Help", "help", None),
    ("error", "Crypto", "crack", "0123456789abcdef0123456789abcdef"),
)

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
a { color: #00a8fc; text-decoration: none; }
</style>%s"""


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
        part = re.sub(r"\[(.+?)\]\((.+?)\)", r'<a href="\2">\1</a>', part)
        part = re.sub(r"^-# (.*)$", r'<span class="small">\1</span>', part, flags=re.M)
        parts.append(part.replace("\n", "<br>"))
    return "".join(parts)


def draw(embed: discord.Embed) -> str:
    fields = "".join(
        f'<div class="name">{html.escape(field.name)}</div>{markdown(field.value)}'
        for field in embed.fields
    )
    return (
        f'<div class="embed" style="border-color: {embed.colour}">'
        f'<div class="title">{html.escape(embed.title)}</div>'
        f"{markdown(embed.description)}{fields}"
        f'<div class="footer">{html.escape(embed.footer.text)}</div></div>'
    )


async def replies(
    bot: UltimateHackingBot, cog_name: str, command: str, text: str | None
) -> list[discord.Embed]:
    """Run a command and return the embeds it showed, in order."""
    interaction = MagicMock(extras={})
    interaction.response.send_message = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    interaction.followup.send = AsyncMock()
    cog = bot.get_cog(cog_name)
    arguments = [] if text is None else [text]
    try:
        await getattr(cog, command).callback(cog, interaction, *arguments)
    except Exception as error:
        await fail(interaction, describe_error(interaction, error))
    calls = (
        interaction.response.send_message.await_args_list
        + interaction.edit_original_response.await_args_list
        + interaction.followup.send.await_args_list
    )
    return [call.kwargs["embed"] for call in calls]


def screenshot(chromium: str, page: str, target: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder, "page.html")
        script = "<script>document.title = document.body.offsetHeight</script>"
        source.write_text(page + script, encoding="utf-8")
        command = [chromium, "--headless", "--hide-scrollbars", "--no-sandbox"]
        # The first run measures the page, the second one takes the picture.
        dom = subprocess.run(
            [*command, "--dump-dom", f"--window-size={WIDTH},2000", source.as_uri()],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        height = re.search(r"<title>(\d+)</title>", dom)[1]
        size = f"--window-size={WIDTH},{height}"
        subprocess.run(
            [*command, f"--screenshot={target}", size, source.as_uri()], check=True
        )


async def main(chromium: str) -> None:
    bot = UltimateHackingBot(Config(token="not.a.token"))
    bot.tree.sync = AsyncMock(return_value=[])
    async with bot:
        await bot.setup_hook()
        for name, *command in PICTURES:
            embeds = await replies(bot, *command)
            # One picture shows the status too. The answer replaces it.
            shown = embeds if name == "ciphey" else embeds[-1:]
            page = PAGE % (WIDTH, "".join(draw(embed) for embed in shown))
            await asyncio.to_thread(screenshot, chromium, page, DOCS / f"{name}.png")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
