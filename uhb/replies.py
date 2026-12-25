"""How the bot's answers look."""

import io

import discord

# Discord's limit for an embed description is 4096 characters. The rest is room
# for the code block and the note about the attachment.
MAX_TEXT = 3900

OK_COLOUR = discord.Colour.green()
ERROR_COLOUR = discord.Colour.red()


def code_block(text: str, language: str = "") -> str:
    """Put text in a code block that it can't break out of."""
    text = text.replace("```", "`\u200b`\u200b`")
    return f"```{language}\n{text}\n```"


def error_embed(message: str) -> discord.Embed:
    return discord.Embed(
        title="Error", description=message[:MAX_TEXT], colour=ERROR_COLOUR
    )


def result(
    title: str,
    text: str,
    *,
    code: bool = False,
    url: str | None = None,
    filename: str = "result.txt",
) -> dict:
    """Build the arguments of a send() call.

    A text that is too long for an embed is cut, with the whole text attached.
    """
    cut = len(text) > MAX_TEXT
    # Cut before escaping, then again after it, because escaping adds characters.
    description = text[:MAX_TEXT]
    if code:
        description = code_block(description)
        if len(description) > MAX_TEXT + 100:
            description = code_block(text[: MAX_TEXT // 2])
            cut = True
    if cut:
        description += f"\nThe full text is in {filename}."

    reply = {
        "embed": discord.Embed(
            title=title[:256], description=description, url=url, colour=OK_COLOUR
        )
    }
    if cut:
        reply["file"] = discord.File(io.BytesIO(text.encode()), filename=filename)
    return reply
