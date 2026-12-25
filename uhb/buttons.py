"""The buttons and the menu below an answer.

Only the person who asked can use them, and they go away in time.
"""

import asyncio
import contextlib
import io
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import discord

from uhb import theme
from uhb.bot import answer_error
from uhb.cooldown import Cooldown
from uhb.errors import UserError
from uhb.services.next_step import Action

# Discord lets the bot change its answer for 15 minutes after the command. The
# buttons have to go before that, or they would stay there and do nothing.
EXPIRES_SECONDS = 10 * 60

# Discord's limits for a menu
MAX_CHOICES = 25
MAX_LABEL = 100

_SHARE_ID = "uhb:share"
_CHOOSE_ID = "uhb:choose"

Run = Callable[[discord.Interaction], Awaitable[None]]
RunWith = Callable[[discord.Interaction, str], Awaitable[None]]


def _button_id(action: Action) -> str:
    return f"uhb:{action.name.lower()}"


def can_share(interaction: discord.Interaction) -> bool:
    """Whether this person may post here, and the bot may do it for them."""
    if interaction.guild_id is None:
        return True
    permissions = interaction.permissions
    if isinstance(interaction.channel, discord.Thread):
        may_post = permissions.send_messages_in_threads
    else:
        may_post = permissions.send_messages
    # In a server that hasn't installed the bot, Discord hides its answers from
    # everybody else unless the person has this permission.
    return may_post and (
        interaction.is_guild_integration() or permissions.use_external_apps
    )


class Buttons(discord.ui.View):
    """Buttons below the answer to `interaction`. Each one works once."""

    def __init__(
        self, interaction: discord.Interaction, *items: discord.ui.Item
    ) -> None:
        super().__init__(timeout=EXPIRES_SECONDS)
        self._asked = interaction
        self._expires = time.monotonic() + EXPIRES_SECONDS
        for item in items:
            self.add_item(item)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        # discord.py starts the timeout again after each press, but Discord doesn't.
        self.timeout = max(self._expires - time.monotonic(), 1)
        if interaction.user.id == self._asked.user.id:
            return True
        await interaction.response.send_message(
            embed=theme.error(
                "Only the person who asked can use this button. "
                "Use the command yourself: `/help` lists them all."
            ),
            ephemeral=True,
        )
        return False

    async def remove(self, item: discord.ui.Item) -> None:
        """Take a used button away. The others stay."""
        self.remove_item(item)
        if self.children:
            await self._change(self)
        else:
            self.stop()
            await self._change(None)

    async def on_timeout(self) -> None:
        await self._change(None)

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,
        /,
    ) -> None:
        await answer_error(interaction, error)

    async def _change(self, view: discord.ui.View | None) -> None:
        # Somebody may have deleted the answer.
        with contextlib.suppress(discord.HTTPException):
            await self._asked.edit_original_response(view=view)


class NextButton(discord.ui.Button[Buttons]):
    """Starts the next step. `cooldown` is for the work that it does itself."""

    def __init__(self, action: Action, run: Run, cooldown: Cooldown | None) -> None:
        super().__init__(
            label=action.value,
            style=discord.ButtonStyle.primary,
            custom_id=_button_id(action),
        )
        self._run = run
        self._cooldown = cooldown

    async def callback(self, interaction: discord.Interaction) -> None:
        # On a cooldown the button stays, to be pressed again later.
        if self._cooldown:
            self._cooldown.use(interaction)
        await asyncio.gather(self.view.remove(self), self._run(interaction))


class ShareButton(discord.ui.Button[Buttons]):
    """Posts a hidden answer for everybody to see, with a link to its message."""

    def __init__(self, reply: dict[str, Any], link: str) -> None:
        super().__init__(
            label="Share", style=discord.ButtonStyle.secondary, custom_id=_SHARE_ID
        )
        self._link = link
        self._embed = reply["embed"].copy()
        # A file can only be sent once, so this keeps what is in it.
        file = reply.get("file")
        self._file = (file.filename, file.fp.getvalue()) if file else None

    async def callback(self, interaction: discord.Interaction) -> None:
        if not can_share(interaction):
            raise UserError(
                "You can't post in this channel. Copy the answer to share it "
                "somewhere else."
            )
        self._embed.set_author(name=f"Shared by {interaction.user.display_name}")
        post: dict[str, Any] = {"content": f"From {self._link}", "embed": self._embed}
        if self._file:
            name, data = self._file
            post["file"] = discord.File(io.BytesIO(data), filename=name)
        await asyncio.gather(
            self.view.remove(self), interaction.response.send_message(**post)
        )


class _PartMenu(discord.ui.Select["Choice"]):
    def __init__(self, texts: Sequence[str], run: RunWith, cooldown: Cooldown) -> None:
        options = []
        for number, text in enumerate(texts[:MAX_CHOICES]):
            label = " ".join(text.split())
            if len(label) > MAX_LABEL:
                label = label[: MAX_LABEL - 1] + "…"
            options.append(discord.SelectOption(label=label, value=str(number)))
        super().__init__(
            placeholder="Choose a part", options=options, custom_id=_CHOOSE_ID
        )
        self._texts = texts
        self._run = run
        self._cooldown = cooldown

    async def callback(self, interaction: discord.Interaction) -> None:
        text = self._texts[int(self.values[0])]
        self._cooldown.use(interaction)
        await self._run(interaction, text)


class Choice(Buttons):
    """A menu to choose one of several texts. It stays, to choose another one."""

    def __init__(
        self,
        interaction: discord.Interaction,
        texts: Sequence[str],
        run: RunWith,
        cooldown: Cooldown,
    ) -> None:
        super().__init__(interaction, _PartMenu(texts, run, cooldown))

    async def on_timeout(self) -> None:
        # Without its menu, the question makes no sense.
        with contextlib.suppress(discord.HTTPException):
            await self._asked.delete_original_response()


class ExpiredButtons(discord.ui.View):
    """Answers the buttons that no view knows any more, after a restart of the bot."""

    def __init__(self) -> None:
        super().__init__(timeout=None)
        for custom_id in (*map(_button_id, Action), _SHARE_ID):
            self.add_item(discord.ui.Button(custom_id=custom_id))
        self.add_item(discord.ui.Select(custom_id=_CHOOSE_ID))
        for item in self.children:
            item.callback = self._expired

    async def _expired(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            embed=theme.error("This has expired. Use the command again."),
            ephemeral=True,
        )
