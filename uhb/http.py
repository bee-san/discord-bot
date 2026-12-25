"""HTTP for the commands, with a time limit, a size limit and readable errors."""

import json
import logging

import aiohttp
from yarl import URL

from uhb import __version__
from uhb.errors import UserError

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10.0
MAX_BYTES = 5 * 1024 * 1024
USER_AGENT = (
    f"UltimateHackingBot/{__version__} "
    "(+https://github.com/bee-san/Ultimate-hacking-bot)"
)


class HttpClient:
    """A wrapper around one aiohttp session, shared by all commands."""

    def __init__(
        self, *, timeout: float = TIMEOUT_SECONDS, max_bytes: int = MAX_BYTES
    ) -> None:
        self._max_bytes = max_bytes
        self._session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=timeout),
            headers={"User-Agent": USER_AGENT},
        )

    async def close(self) -> None:
        await self._session.close()

    async def get_text(self, url: str) -> str | None:
        """Return the body, or None if the server answers 404."""
        # The path can hold what the user typed, so only the host is logged.
        host = URL(url).host
        try:
            async with self._session.get(url) as response:
                if response.status == 404:
                    return None
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.content.iter_chunked(64 * 1024):
                    body += chunk
                    if len(body) > self._max_bytes:
                        raise UserError(
                            f"The answer from {host} is too big. Try something else."
                        )
        except TimeoutError as error:
            logger.warning("%s timed out", host)
            raise UserError(
                f"{host} took too long to answer. Try again later."
            ) from error
        except aiohttp.ClientResponseError as error:
            logger.warning("%s answered HTTP %s", host, error.status)
            raise UserError(
                f"{host} answered with an error (HTTP {error.status}). Try again later."
            ) from error
        except aiohttp.ClientError as error:
            logger.warning("%s is unreachable: %s", host, type(error).__name__)
            raise UserError(f"Could not reach {host}. Try again later.") from error
        return body.decode("utf-8", errors="replace")

    async def get_json(self, url: str) -> object | None:
        """Return the parsed body, or None if the server answers 404."""
        text = await self.get_text(url)
        if text is None:
            return None
        try:
            return json.loads(text)
        except ValueError as error:
            host = URL(url).host
            logger.warning("%s sent something that isn't JSON", host)
            raise UserError(
                f"Could not read the answer from {host}. Try again later."
            ) from error
