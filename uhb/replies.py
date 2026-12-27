"""Send answers: first a status, which then turns into the answer or an error.

Everything the bot says with an embed goes through here, because this adds the link
to the website.
"""

import io
from typing import Any

import discord

from uhb import theme

# Set in Interaction.extras once the answer is there, so that an error after it
# doesn't replace it.
_ANSWERED = "answered"


def _signed(reply: dict[str, Any]) -> dict[str, Any]:
    return {**reply, "embed": theme.with_website(reply["embed"])}


async def respond(
    interaction: discord.Interaction, reply: dict[str, Any], *, hidden: bool
) -> None:
    """Send the first message for a command or a button."""
    await interaction.response.send_message(**_signed(reply), ephemeral=hidden)


async def start(
    interaction: discord.Interaction, status: str, text: str, *, hidden: bool
) -> None:
    """Show at once that the command is running, and what it does."""
    await respond(interaction, {"embed": theme.working(status, text)}, hidden=hidden)


async def finish(
    interaction: discord.Interaction, *results: dict[str, Any], hidden: bool
) -> None:
    """Turn the status into the first result, and send the others after it."""
    first, *others = map(_signed, results)
    changes = {name: first[name] for name in ("embed", "view") if name in first}
    files = [first["file"]] if "file" in first else []
    await interaction.edit_original_response(**changes, attachments=files)
    interaction.extras[_ANSWERED] = True
    for other in others:
        await interaction.followup.send(**other, ephemeral=hidden)


async def fail(interaction: discord.Interaction, message: str) -> None:
    """Show an error in place of the status, or by itself if there is none."""
    reply = {"embed": theme.error(message)}
    if not interaction.response.is_done():
        await respond(interaction, reply, hidden=True)
    elif interaction.extras.get(_ANSWERED):
        await interaction.followup.send(**_signed(reply), ephemeral=True)
    else:
        await interaction.edit_original_response(**_signed(reply))


def result(
    title: str,
    text: str,
    *,
    code: bool = False,
    url: str | None = None,
    source: str | None = None,
    filename: str = "result.txt",
    sure: bool = True,
) -> dict[str, Any]:
    """Build one result for finish(). Buttons go into its "view".

    A text that is too long for an embed is cut, with the whole text attached. If it
    isn't `sure` that this is the answer, it doesn't look like one.
    """
    limit = theme.MAX_TEXT if sure else theme.MAX_UNSURE
    if code:
        cut = len(theme.escape_code(text)) > limit
        description = theme.code_block(text, limit=limit)
    else:
        cut = len(text) > limit
        description = text[:limit]
    if cut:
        description += f"\nThe full text is in {filename}."

    if sure:
        embed = theme.answer(title, description, source=source)
    else:
        embed = theme.hint(title, description)
    embed.url = url
    reply: dict[str, Any] = {"embed": embed}
    if cut:
        reply["file"] = discord.File(io.BytesIO(text.encode()), filename=filename)
    return reply
