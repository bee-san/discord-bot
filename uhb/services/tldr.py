"""Fetch a page of tldr-pages, short examples for command line tools."""

import re
from dataclasses import dataclass

from uhb.errors import UserError
from uhb.http import HttpClient

RAW_URL = "https://raw.githubusercontent.com/tldr-pages/tldr/main/pages/{page}.md"
PAGE_URL = "https://github.com/tldr-pages/tldr/blob/main/pages/{page}.md"
PLATFORMS = ("common", "linux", "windows", "osx", "android")

_NAME = re.compile(r"[a-z0-9][a-z0-9._+-]*")


@dataclass(frozen=True)
class Page:
    title: str
    text: str
    url: str


def page_name(command: str) -> str:
    """tldr-pages names the page of `git commit` git-commit."""
    name = "-".join(command.lower().split())
    if not _NAME.fullmatch(name):
        raise UserError("This is not the name of a command. Try tar or git commit.")
    return name


def parse_page(markdown: str, name: str, url: str) -> Page:
    """Take the title out, and turn {{placeholders}} into <placeholders>."""
    first, _, rest = markdown.strip().partition("\n")
    title = first.removeprefix("# ").strip() if first.startswith("# ") else name
    text = rest if first.startswith("# ") else markdown
    # {{[-x|--extract]}} is a choice between the short and the long option.
    text = re.sub(r"\{\{(\[[^\]]+\])\}\}", r"\1", text)
    text = re.sub(r"\{\{(.+?)\}\}", r"<\1>", text)
    return Page(title=title, text=text.strip(), url=url)


async def find_page(http: HttpClient, command: str) -> Page:
    name = page_name(command)
    for platform in PLATFORMS:
        page = f"{platform}/{name}"
        markdown = await http.get_text(RAW_URL.format(page=page))
        if markdown is not None:
            return parse_page(markdown, name, PAGE_URL.format(page=page))
    raise UserError("There is no tldr page for this command. Check the spelling.")
