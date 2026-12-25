"""Read the text of a Discord message that somebody right-clicked."""

from collections.abc import Iterator

import discord

from uhb.errors import UserError
from uhb.services.message_text import plain_text


def _texts(message: discord.Message | discord.MessageSnapshot) -> Iterator[str]:
    yield message.content
    for embed in message.embeds:
        # The other types are previews of links.
        if embed.type == "rich":
            yield embed.title or ""
            yield embed.description or ""
            for field in embed.fields:
                yield field.name or ""
                yield field.value or ""


def read_message(message: discord.Message) -> str:
    """The text of a message, its embeds and what it forwards.

    Discord limits these to 4,000 characters of text and 6,000 in embeds.
    """
    sources = [message, *message.message_snapshots]
    text = "\n".join(text for source in sources for text in _texts(source) if text)
    if plain_text(text):
        return text
    if any(source.attachments for source in sources):
        raise UserError(
            "This message has a file, but no text. The bot doesn't open files: copy "
            "the text in it into `/ciphey` or `/identify`."
        )
    raise UserError("There is no text in this message. Choose one with text in it.")


def link_to(message: discord.Message, interaction: discord.Interaction) -> str:
    # message.jump_url is wrong for a server that the bot isn't in.
    server = interaction.guild_id or "@me"
    return f"https://discord.com/channels/{server}/{message.channel.id}/{message.id}"
