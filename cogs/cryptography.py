"""Commands for encoded, encrypted and hashed text.

decode(), crack_hash() and name() do the work of /ciphey, /crack and /identify.
The buttons call them too, and anything else that starts from a text can.
"""

import time
from typing import Any, Literal

import discord
from discord import app_commands
from discord.ext import commands

from uhb import answers, theme
from uhb.bot import UltimateHackingBot
from uhb.buttons import ExpiredButtons, NextStep
from uhb.cooldown import Cooldown
from uhb.replies import finish, result, start
from uhb.services import encoding
from uhb.services.ciphey import Ciphey
from uhb.services.cracking import Weakpass, find_hash
from uhb.services.next_step import (
    Action,
    Step,
    clean,
    next_step,
    step_after_decoding,
)

Text = app_commands.Range[str, 1, 4000]
Crib = app_commands.Range[str, 3, 100]


# /help shows the name as the title of the category.
class Cryptography(commands.Cog, name="Crypto"):
    def __init__(self, bot: UltimateHackingBot) -> None:
        self.bot = bot
        self.hidden = bot.config.hidden_replies
        self.weakpass = Weakpass(bot.http_client)
        self.ciphey_runner = Ciphey(
            timeout=bot.config.ciphey_timeout_seconds,
            max_parallel=bot.config.ciphey_max_parallel,
        )
        seconds = bot.config.cooldown_seconds
        self.decoding = Cooldown(3, seconds)
        self.cracking = Cooldown(5, seconds)
        self.identifying = Cooldown(5, seconds)

    async def cog_load(self) -> None:
        self.bot.add_view(ExpiredButtons())

    @app_commands.command(description="Decode or decrypt text without knowing how")
    @app_commands.describe(
        text="The encoded or encrypted text",
        crib="A word you know is in the answer, for example flag{",
    )
    async def ciphey(
        self, interaction: discord.Interaction, text: Text, crib: Crib | None = None
    ) -> None:
        self.decoding.use(interaction)
        await self.decode(interaction, text, crib=crib)

    @app_commands.command(description="Look up the password behind a hash")
    @app_commands.describe(hash="An MD5, NTLM, SHA-1 or SHA-256 hash")
    async def crack(self, interaction: discord.Interaction, hash: Text) -> None:
        self.cracking.use(interaction)
        await self.crack_hash(interaction, hash)

    @app_commands.command(description="Find out what a hash or other text could be")
    @app_commands.describe(text="A hash, key, address, token or ID")
    async def identify(self, interaction: discord.Interaction, text: Text) -> None:
        self.identifying.use(interaction)
        await self.name(interaction, text)

    @app_commands.command(description="Write text in Base64, hex, ROT13 or Morse code")
    @app_commands.describe(format="How to write it", text="The text to encode")
    async def encode(
        self,
        interaction: discord.Interaction,
        format: Literal["Base64", "Hex", "ROT13", "Morse"],
        text: Text,
    ) -> None:
        reply = result(format, encoding.ENCODERS[format](text), code=True)
        await interaction.response.send_message(**reply, ephemeral=self.hidden)

    @app_commands.command(description="Hash text with MD5, SHA-1, SHA-256 and SHA-512")
    @app_commands.describe(text="The text to hash")
    async def hash(self, interaction: discord.Interaction, text: Text) -> None:
        reply = result("Hashes", encoding.hash_text(text), code=True)
        await interaction.response.send_message(**reply, ephemeral=self.hidden)

    @app_commands.command(description="Read a JSON Web Token without its key")
    @app_commands.describe(token="Three parts with dots between them")  # noqa: S106
    async def jwt(self, interaction: discord.Interaction, token: Text) -> None:
        header, payload = encoding.read_jwt(token)
        reply = result(
            "JSON Web Token", f"// Header\n{header}\n\n// Payload\n{payload}", code=True
        )
        reply["embed"].add_field(name="Signature", value=answers.SIGNATURE)
        await interaction.response.send_message(**reply, ephemeral=self.hidden)

    async def decode(
        self,
        interaction: discord.Interaction,
        text: str,
        *,
        crib: str | None = None,
        hidden: bool | None = None,
    ) -> None:
        """Answer with the plaintext of a text. The caller counts the cooldown."""
        hidden = self.hidden if hidden is None else hidden
        text = clean(text)
        await start(
            interaction,
            theme.DECRYPTING,
            "Ciphey is looking for a way to read this text.",
            hidden=hidden,
        )
        answer = await self.ciphey_runner.decode(text, crib)
        step = None
        if answer.status == "decoded" or any(part.path for part in answer.parts):
            reply = answers.decoded(answer)
        elif answer.status == "plain":
            step = step_after_decoding(text, ())
            reply = answers.readable(answer, crib, step)
        else:
            step = step_after_decoding(text, answer.guesses)
            if answer.hashes:
                tried = "Ciphey tried common passwords, and none of them fits."
                reply = answers.is_hash(answer.hashes, tried, step)
            else:
                reply = answers.not_decoded(answer, crib, step)
        self._add_button(interaction, reply, step, hidden)
        await finish(interaction, reply, hidden=hidden)

    async def crack_hash(
        self,
        interaction: discord.Interaction,
        text: str,
        *,
        hidden: bool | None = None,
    ) -> None:
        """Answer with the password of a hash. The caller counts the cooldown."""
        hidden = self.hidden if hidden is None else hidden
        text = clean(text)
        digest = find_hash(text)
        doing = (
            f"Looking this hash up in {answers.WEAKPASS}."
            if digest
            else "Reading this."
        )
        await start(interaction, theme.JACKING_IN, doing, hidden=hidden)
        if digest:
            started = time.monotonic()
            cracked = await self.weakpass.look_up(digest)
            if cracked:
                seconds = time.monotonic() - started
                reply = answers.cracked(cracked, digest, seconds)
                await finish(interaction, reply, hidden=hidden)
                return

        text = digest or text
        identified = await self.ciphey_runner.identify(text)
        step = next_step(
            text, identified.guesses, has_encoded_part=identified.has_encoded_part
        )
        if step and step.action is Action.CRACK:
            step = None  # That is what was just tried.
        reply = answers.not_cracked(identified, digest, step)
        self._add_button(interaction, reply, step, hidden)
        await finish(interaction, reply, hidden=hidden)

    async def name(
        self,
        interaction: discord.Interaction,
        text: str,
        *,
        hidden: bool | None = None,
    ) -> None:
        """Answer with what a text could be. The caller counts the cooldown."""
        hidden = self.hidden if hidden is None else hidden
        text = clean(text)
        await start(
            interaction,
            theme.JACKING_IN,
            "Comparing this text with known encodings, hashes and formats.",
            hidden=hidden,
        )
        identified = await self.ciphey_runner.identify(text)
        step = next_step(
            text, identified.guesses, has_encoded_part=identified.has_encoded_part
        )
        reply = answers.identified_as(identified, step)
        self._add_button(interaction, reply, step, hidden)
        await finish(interaction, reply, hidden=hidden)

    def _add_button(
        self,
        interaction: discord.Interaction,
        reply: dict[str, Any],
        step: Step | None,
        hidden: bool,
    ) -> None:
        """Put the button for the next step below a reply, if there is one."""
        if step is None:
            return
        if step.action is Action.CRACK:
            cooldown, method = self.cracking, self.crack_hash
        else:
            cooldown, method = self.decoding, self.decode

        async def run(pressed: discord.Interaction) -> None:
            await method(pressed, step.text, hidden=hidden)

        reply["view"] = NextStep(interaction, step.action, cooldown, run)


async def setup(bot: UltimateHackingBot) -> None:
    await bot.add_cog(Cryptography(bot))
