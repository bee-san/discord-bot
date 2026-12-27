"""Commands for encoded, encrypted and hashed text.

decode(), crack_hash() and name() do the work of /ciphey, /crack and /identify.
The buttons and the menus of a message call them too. The answer to a message is
hidden, and `link` is the link to that message: whoever asked can share the answer
with it. What people type without a slash ($ciphey) is a TypedRequest, which stands
in for the interaction.
"""

import contextlib
import time
from collections.abc import Sequence
from typing import Any, Literal

import discord
from discord import app_commands
from discord.ext import commands

from uhb import answers, theme
from uhb.bot import UltimateHackingBot, answer_error, describe_error
from uhb.buttons import (
    MAX_CHOICES,
    Buttons,
    Choice,
    ExpiredButtons,
    NextButton,
    ShareButton,
    can_share,
)
from uhb.cooldown import Cooldown
from uhb.errors import UserError
from uhb.messages import link_to, read_message
from uhb.replies import finish, respond, result, start
from uhb.services import encoding
from uhb.services.ciphey import Ciphey
from uhb.services.cracking import Weakpass, find_hash
from uhb.services.message_text import encoded_parts, plain_text
from uhb.services.next_step import (
    Action,
    Step,
    clean,
    next_steps,
    step_after_decoding,
)
from uhb.typed import DECODE, IDENTIFY, TypedRequest, parse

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
        # Everybody sees the answer to a typed command, so nobody gets "Slow down"
        # more than once.
        self.slowing_down = Cooldown(1, seconds)
        # discord.py has no decorator for the menus of a cog.
        self.menus = (
            app_commands.ContextMenu(
                name="Decode with Ciphey", callback=self.decode_message
            ),
            app_commands.ContextMenu(
                name="What is this?", callback=self.identify_message
            ),
        )

    async def cog_load(self) -> None:
        self.bot.add_view(ExpiredButtons())
        for menu in self.menus:
            self.bot.tree.add_command(menu)

    async def cog_unload(self) -> None:
        for menu in self.menus:
            self.bot.tree.remove_command(menu.name, type=menu.type)

    async def decode_message(
        self, interaction: discord.Interaction, message: discord.Message
    ) -> None:
        """Decode the part of a message that needs it, or ask which one."""
        step = Step(Action.DECODE, tuple(encoded_parts(read_message(message))))
        if len(step.texts) == 1:
            self.decoding.use(interaction)
        await self._take(interaction, step, link_to(message, interaction))

    async def identify_message(
        self, interaction: discord.Interaction, message: discord.Message
    ) -> None:
        """Say what is in a message."""
        text = read_message(message)
        self.identifying.use(interaction)
        await self.name(
            interaction,
            plain_text(text),
            parts=encoded_parts(text),
            link=link_to(message, interaction),
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        """Answer $ciphey and $what. This runs for every message there is."""
        typed = parse(message.content)
        if typed is None or message.author.bot or message.webhook_id:
            return
        if message.type in (discord.MessageType.default, discord.MessageType.reply):
            await self.answer_typed(message, *typed)

    async def answer_typed(
        self, message: discord.Message, command: str, text: str
    ) -> None:
        """Do what /ciphey or /identify does, for a text or the message replied to."""
        request = TypedRequest(message, f"${command}")
        cooldown = self.identifying if command == IDENTIFY else self.decoding
        try:
            cooldown.use(request)
        except app_commands.CommandOnCooldown as error:
            with contextlib.suppress(app_commands.CommandOnCooldown):
                self.slowing_down.use(request)
                await answer_error(request, error)
            return
        if missing := request.missing_permissions():
            error = app_commands.BotMissingPermissions(missing)
            # Without an embed, because that can be what is missing.
            with contextlib.suppress(discord.HTTPException):
                await message.channel.send(
                    f"{describe_error(request, error)}\n{theme.WEBSITE_LINE}",
                    suppress_embeds=True,
                )
            return
        try:
            if text:
                method = self.name if command == IDENTIFY else self.decode
                await method(request, text)
            elif message.type is discord.MessageType.reply:
                await self._answer_reply(request, message.reference, command)
            else:
                usage = {"embed": answers.typed_usage(command)}
                await respond(request, usage, hidden=False)
        except Exception as error:
            await answer_error(request, error)

    async def _answer_reply(
        self,
        request: TypedRequest,
        reference: discord.MessageReference | None,
        command: str,
    ) -> None:
        """Read the message that a typed command replies to."""
        original = reference.resolved if reference else None
        if not isinstance(original, discord.Message):
            raise UserError(
                "The message you replied to can't be read. Copy its text and write "
                f"`${command} text`."
            )
        text = read_message(original)
        parts = encoded_parts(text)
        if command == DECODE:
            await self._take(request, Step(Action.DECODE, tuple(parts)), None)
        else:
            await self.name(request, plain_text(text), parts=parts)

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
        await respond(interaction, reply, hidden=self.hidden)

    @app_commands.command(description="Hash text with MD5, SHA-1, SHA-256 and SHA-512")
    @app_commands.describe(text="The text to hash")
    async def hash(self, interaction: discord.Interaction, text: Text) -> None:
        reply = result("Hashes", encoding.hash_text(text), code=True)
        await respond(interaction, reply, hidden=self.hidden)

    @app_commands.command(description="Read a JSON Web Token without its key")
    @app_commands.describe(token="Three parts with dots between them")  # noqa: S106
    async def jwt(self, interaction: discord.Interaction, token: Text) -> None:
        header, payload = encoding.read_jwt(token)
        reply = result(
            "JSON Web Token", f"// Header\n{header}\n\n// Payload\n{payload}", code=True
        )
        reply["embed"].add_field(name="Signature", value=answers.SIGNATURE)
        await respond(interaction, reply, hidden=self.hidden)

    async def decode(
        self,
        interaction: discord.Interaction,
        text: str,
        *,
        crib: str | None = None,
        link: str | None = None,
    ) -> None:
        """Answer with the plaintext of a text. The caller counts the cooldown."""
        text = clean(text)
        await start(
            interaction,
            theme.DECRYPTING,
            "Ciphey is looking for a way to read this text.",
            hidden=self._hides(link),
        )
        answer = await self.ciphey_runner.decode(text, crib)
        step = None
        solved = answer.status == "decoded" or any(part.path for part in answer.parts)
        if solved:
            reply = answers.decoded(answer)
            if answer.is_hash:
                step = step_after_decoding(answer.plaintext, ())
        elif answer.status == "plain":
            step = step_after_decoding(text, ())
            reply = answers.readable(answer, crib, step)
        else:
            step = step_after_decoding(text, answer.guesses)
            if answer.inside:
                reply = answers.partly_decoded(answer, crib, step)
            elif answer.hashes:
                tried = "Ciphey tried common passwords, and none of them fits."
                reply = answers.is_hash(answer.hashes, tried, step)
            else:
                reply = answers.not_decoded(answer, crib, step)
            answers.add_matches(reply, answer.matches)
        # An answer about some parts of a text shows them already.
        if link and not (solved and answer.parts):
            answers.add_text(reply, text)
        await self._answer(
            interaction,
            reply,
            [step] if step else [],
            link=link,
            shared=reply if solved else None,
        )

    async def crack_hash(
        self, interaction: discord.Interaction, text: str, *, link: str | None = None
    ) -> None:
        """Answer with the password of a hash. The caller counts the cooldown."""
        text = clean(text)
        digest = find_hash(text)
        doing = (
            f"Looking this hash up in {answers.WEAKPASS}."
            if digest
            else "Reading this."
        )
        await start(interaction, theme.JACKING_IN, doing, hidden=self._hides(link))
        if digest:
            started = time.monotonic()
            cracked = await self.weakpass.look_up(digest)
            if cracked:
                seconds = time.monotonic() - started
                reply = answers.cracked(cracked, digest, seconds)
                await self._answer(interaction, reply, link=link, shared=reply)
                return

        text = digest or text
        identified = await self.ciphey_runner.identify(text)
        steps = next_steps(
            text, identified.guesses, has_encoded_part=identified.has_encoded_part
        )
        # Crack is what was just tried.
        steps = [step for step in steps if step.action is not Action.CRACK]
        reply = answers.not_cracked(identified, digest, steps[0] if steps else None)
        await self._answer(interaction, reply, steps, link=link)

    async def name(
        self,
        interaction: discord.Interaction,
        text: str,
        *,
        parts: Sequence[str] = (),
        link: str | None = None,
    ) -> None:
        """Answer with what a text could be. The caller counts the cooldown.

        `parts` is what the Decode button offers, instead of the whole text.
        """
        text = clean(text)
        await start(
            interaction,
            theme.JACKING_IN,
            "Comparing this text with known encodings, hashes and formats.",
            hidden=self._hides(link),
        )
        identified = await self.ciphey_runner.identify(text)
        steps = next_steps(
            text,
            identified.guesses,
            has_encoded_part=identified.has_encoded_part,
            encoded_parts=parts,
        )
        await self._answer(
            interaction,
            answers.identified_as(identified, steps),
            steps,
            link=link,
            shared=answers.identified_as(identified, steps, with_buttons=False),
        )

    def _hides(self, link: str | None) -> bool:
        return self.hidden or link is not None

    async def _answer(
        self,
        interaction: discord.Interaction,
        reply: dict[str, Any],
        steps: Sequence[Step] = (),
        *,
        link: str | None,
        shared: dict[str, Any] | None = None,
    ) -> None:
        """Send a reply with its buttons. `shared` is what Share posts."""
        buttons: list[discord.ui.Item] = [self._button(step, link) for step in steps]
        if link and shared and can_share(interaction):
            buttons.append(ShareButton(shared, link))
        if buttons:
            reply["view"] = Buttons(interaction, *buttons)
        await finish(interaction, reply, hidden=self._hides(link))

    def _button(self, step: Step, link: str | None) -> NextButton:
        async def run(pressed: discord.Interaction) -> None:
            await self._take(pressed, step, link)

        # Asking which text costs nothing. What the person then chooses does.
        cooldown = self._cooldown(step.action) if len(step.texts) == 1 else None
        return NextButton(step.action, run, cooldown)

    def _cooldown(self, action: Action) -> Cooldown:
        return self.cracking if action is Action.CRACK else self.decoding

    async def _take(
        self, interaction: discord.Interaction, step: Step, link: str | None
    ) -> None:
        """Take a step for its only text, or ask for which one.

        If there is only one, the caller counts the cooldown.
        """
        method = self.crack_hash if step.action is Action.CRACK else self.decode
        if len(step.texts) == 1:
            await method(interaction, step.texts[0], link=link)
            return

        async def run(chosen: discord.Interaction, text: str) -> None:
            await method(chosen, text, link=link)

        question = {
            "embed": answers.choose(step.action, len(step.texts), MAX_CHOICES),
            "view": Choice(interaction, step.texts, run, self._cooldown(step.action)),
        }
        await respond(interaction, question, hidden=self._hides(link))


async def setup(bot: UltimateHackingBot) -> None:
    await bot.add_cog(Cryptography(bot))
