"""Look a binary up in GTFOBins (Unix) and LOLBAS (Windows)."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from difflib import get_close_matches

from uhb.errors import UserError
from uhb.http import HttpClient

GTFOBINS_URL = "https://gtfobins.org/api.json"
LOLBAS_URL = "https://lolbas-project.github.io/api/lolbas.json"
MAX_AGE = 24 * 60 * 60


@dataclass(frozen=True)
class Binary:
    name: str
    source: str
    url: str
    text: str


Index = dict[str, Binary]


def index_gtfobins(data: dict) -> Index:
    labels = {key: value["label"] for key, value in data["functions"].items()}
    executables = data["executables"]
    index = {}
    for name in executables:
        target = name
        # An alias can point to another alias: rview, view, vim.
        while "alias" in executables[target]:
            target = executables[target]["alias"]
        index[name.lower()] = Binary(
            name=name,
            source="GTFOBins",
            url=f"https://gtfobins.org/gtfobins/{target}/",
            text=_gtfobins_text(executables[target], labels),
        )
    return index


def _gtfobins_text(entry: dict, labels: dict[str, str]) -> str:
    parts = []
    if "comment" in entry:
        parts.append(f"# {entry['comment']}")
    for function, examples in entry["functions"].items():
        for example in examples:
            contexts = ", ".join(example["contexts"])
            lines = [f"# {labels.get(function, function)} ({contexts})"]
            if "comment" in example:
                lines.append(f"# {example['comment']}")
            lines.append(example["code"])
            parts.append("\n".join(lines))
    return "\n\n".join(parts)


def index_lolbas(data: list[dict]) -> Index:
    index = {}
    for entry in data:
        binary = Binary(
            name=entry["Name"],
            source="LOLBAS",
            url=entry["url"],
            text="\n\n".join(
                f"# {command['Category']}: {command['Description']}\n{command['Command']}"
                for command in entry["Commands"]
            ),
        )
        name = entry["Name"].lower()
        index[name] = binary
        # "certutil" finds certutil.exe, unless something else has that name.
        index.setdefault(name.rpartition(".")[0] or name, binary)
    return index


class Catalogue:
    """One downloaded index, kept for a day."""

    def __init__(self, http: HttpClient, url: str, build: Callable[..., Index]) -> None:
        self._http = http
        self._url = url
        self._build = build
        self._index: Index = {}
        self._expires = 0.0
        self._lock = asyncio.Lock()

    async def index(self) -> Index:
        async with self._lock:
            if time.monotonic() >= self._expires:
                try:
                    data = await self._http.get_json(self._url)
                    if data is None:
                        raise UserError(
                            "The list of binaries has moved, so the bot needs an update."
                        )
                    self._index = self._build(data)
                except UserError:
                    # An old list is better than none.
                    if not self._index:
                        raise
                self._expires = time.monotonic() + MAX_AGE
            return self._index


class Binaries:
    def __init__(self, http: HttpClient) -> None:
        self._catalogues = (
            Catalogue(http, GTFOBINS_URL, index_gtfobins),
            Catalogue(http, LOLBAS_URL, index_lolbas),
        )

    async def find(self, name: str) -> list[Binary]:
        """Return the entries for a binary. tar, for example, is in both lists."""
        name = name.strip().lower()
        indexes = await asyncio.gather(*(c.index() for c in self._catalogues))
        found = [index[name] for index in indexes if name in index]
        if not found:
            names = {known for index in indexes for known in index}
            raise UserError(_not_found(name, names))
        return found


def _not_found(name: str, names: set[str]) -> str:
    message = "This binary is not in GTFOBins or LOLBAS."
    similar = get_close_matches(name, sorted(names), n=3)
    if similar:
        return f"{message} Did you mean {', '.join(similar)}?"
    return f"{message} Check the spelling, or try `/tldr`."
