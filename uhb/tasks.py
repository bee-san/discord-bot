"""Background task loops that log their failures and keep running.

``discord.ext.tasks`` stops a loop on any exception that isn't a network error
(``ValueError``, ``discord.HTTPException``...). The loop's task ends, and
unless an error handler was attached the exception is only visible if someone
reads the task's exception. ``logged_loop`` wraps the body so every exception
is logged with a traceback and the next iteration still runs.
"""

import functools
import logging
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from discord.ext import tasks

logger = logging.getLogger(__name__)

_F = TypeVar("_F", bound=Callable[..., Awaitable[Any]])


def logged_loop(**options: Any) -> Callable[[_F], tasks.Loop[_F]]:
    """Like ``tasks.loop(**options)``, but a failing iteration is logged.

    Use it as a decorator in place of ``@tasks.loop(...)``:

        @logged_loop(seconds=60)
        async def refresh(self) -> None:
            ...

    An exception in the body is logged with its traceback and the loop sleeps
    and runs again. An exception outside the body (in before_loop or
    after_loop) stops the loop, and the error handler logs that too.
    """

    def decorator(func: _F) -> tasks.Loop[_F]:
        @functools.wraps(func)
        async def body(*args: Any, **kwargs: Any) -> None:
            try:
                await func(*args, **kwargs)
            except Exception:
                logger.exception("Background task %s failed", func.__qualname__)

        loop = tasks.loop(**options)(body)

        @loop.error
        async def _log_error(*args: Any) -> None:
            # discord.py passes the cog instance first when the loop is a
            # method on a cog, so the exception is the last argument.
            error = args[-1] if args else None
            logger.error(
                "Background task %s stopped: %r",
                func.__qualname__,
                error,
                exc_info=error if isinstance(error, BaseException) else None,
            )

        return loop

    return decorator
