"""The buttons below an answer that start the next step."""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable

import discord

from uhb import theme
from uhb.bot import answer_error
from uhb.cooldown import Cooldown
from uhb.services.next_step import Action

# Discord lets the bot change its answer for 15 minutes after the command. The
# buttons have to go before that, or they would stay there and do nothing.
EXPIRES_SECONDS = 10 * 60

Run = Callable[[discord.Interaction], Awaitable[None]]


def _button_id(action: Action) -> str:
    return f"uhb:{action.name.lower()}"


class _NextButton(discord.ui.Button["NextStep"]):
    def __init__(self, action: Action) -> None:
        super().__init__(
            label=action.value,
            style=discord.ButtonStyle.primary,
            custom_id=_button_id(action),
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.view.start(interaction)


class NextStep(discord.ui.View):
    """One button for the person who asked. It works once.

    `interaction` is the one that this view answers.
    """

    def __init__(
        self,
        interaction: discord.Interaction,
        action: Action,
        cooldown: Cooldown,
        run: Run,
    ) -> None:
        super().__init__(timeout=EXPIRES_SECONDS)
        self._asked = interaction
        self._cooldown = cooldown
        self._run = run
        self.add_item(_NextButton(action))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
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

    async def start(self, interaction: discord.Interaction) -> None:
        # On a cooldown the button stays, to be pressed again later.
        self._cooldown.use(interaction)
        # From here on a second press does nothing.
        self.stop()
        await asyncio.gather(self._run(interaction), self._remove())

    async def on_timeout(self) -> None:
        await self._remove()

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,
        /,
    ) -> None:
        await answer_error(interaction, error)

    async def _remove(self) -> None:
        # Somebody may have deleted the answer.
        with contextlib.suppress(discord.HTTPException):
            await self._asked.edit_original_response(view=None)


class ExpiredButtons(discord.ui.View):
    """Answers the buttons that no view knows any more, after a restart of the bot."""

    def __init__(self) -> None:
        super().__init__(timeout=None)
        for action in Action:
            self.add_item(_NextButton(action))

    async def start(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            embed=theme.error("This button has expired. Use the command again."),
            ephemeral=True,
        )
