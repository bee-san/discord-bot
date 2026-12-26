"""The README and the website say what the bot really does."""

import ast
import html
import re
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import discord
import pytest
from discord import app_commands

from uhb.bot import UltimateHackingBot
from uhb.config import Config
from uhb.typed import _COMMANDS

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
PAGES = ("index.html", "privacy.html", "terms.html")
README = (ROOT / "README.md").read_text(encoding="utf-8")
CODE = [*ROOT.glob("cogs/*.py"), *ROOT.glob("uhb/**/*.py")]

# What needs a permission in a channel. An answer to a slash command, a button or a
# menu needs none, but one to a typed command is a message like any other.
ACTS = {
    *("send", "reply", "forward", "publish", "pin", "unpin", "add_reaction"),
    *("create_thread", "fetch_message", "history", "purge", "typing"),
    *("add_roles", "remove_roles", "ban", "kick", "move_to"),
}


class Page(HTMLParser):
    """The links, the anchors and the table rows of a page."""

    def __init__(self, name):
        super().__init__()
        self.links, self.ids, self.rows = [], set(), []
        self._cell = False
        self.feed((DOCS / name).read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.links += [attrs[name] for name in ("href", "src") if name in attrs]
        self.ids.add(attrs.get("id"))
        if tag == "tr":
            self.rows.append([])
        elif tag in ("th", "td"):
            self.rows[-1].append("")
            self._cell = True

    def handle_endtag(self, tag):
        if tag in ("th", "td"):
            self._cell = False

    def handle_data(self, data):
        if self._cell:
            self.rows[-1][-1] += data


def readme_commands():
    table = README.partition("| Command | What it does | Example |")[2]
    lines = table.partition("\n\n")[0].splitlines()[2:]
    rows = []
    for line in lines:
        text = re.sub(r"\[(.+?)\]\(.+?\)", r"\1", line).replace("`", "")
        rows.append([cell.strip() for cell in text.strip("|").split("|")])
    return rows


@pytest.fixture
async def commands(monkeypatch):
    bot = UltimateHackingBot(Config(token="secret"))
    monkeypatch.setattr(bot.tree, "sync", AsyncMock(return_value=[]))
    async with bot:
        await bot.setup_hook()
        yield {command.name: command for command in bot.tree.get_commands()}


def test_the_readme_has_every_command(commands):
    rows = readme_commands()
    assert sorted(name.removeprefix("/") for name, _, _ in rows) == sorted(commands)
    for name, what, example in rows:
        command = commands[name.removeprefix("/")]
        if isinstance(command, app_commands.ContextMenu):
            assert not name.startswith("/")
            continue
        assert what.startswith(command.description)

        # An example is what a person would type.
        typed, *values = re.split(r" (?=\w+:)", example)
        assert typed == name == f"/{command.name}"
        values = dict(value.split(":", 1) for value in values)
        options = {option.name: option for option in command.parameters}
        assert values.keys() <= options.keys()
        for option in options.values():
            assert option.name in values or not option.required
            if option.choices:
                assert values[option.name] in [c.value for c in option.choices]


def test_the_website_has_the_commands_of_the_readme():
    rows = [
        [cell.replace("\N{RIGHT SINGLE QUOTATION MARK}", "'") for cell in row]
        for row in Page("index.html").rows
    ]
    assert rows[1:] == readme_commands()


@pytest.mark.parametrize("name", PAGES)
def test_the_links_between_the_pages_work(name):
    # pages.yml puts these two next to the pages.
    published = {"icon.svg", "banner.png"} | {file.name for file in DOCS.iterdir()}
    for link in Page(name).links:
        if link.startswith("https://"):
            continue
        file, _, anchor = link.partition("#")
        file = file.removeprefix("./") or (name if link[0] == "#" else "index.html")
        assert file in published
        assert not anchor or anchor in Page(file).ids


def test_the_privacy_policy_names_every_service():
    # Discord aside, uhb/services/ has everything that the bot sends requests to.
    hosts = {
        urlsplit(node.value).hostname
        for file in ROOT.glob("uhb/services/*.py")
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant)
        and str(node.value).startswith("https://")
        # Only a link in the answer
        and "/tldr/blob/" not in node.value
        and "/gtfobins/" not in node.value
    }
    assert "weakpass.com" in hosts
    policy = (DOCS / "privacy.html").read_text(encoding="utf-8")
    assert [host for host in hosts if host not in policy] == []


def test_the_pages_say_how_the_bot_reads_messages():
    promise = (
        "For this, Discord sends the bot every message in the channels it can see, and "
        "every direct message to it. The bot only reads the ones that start with "
        "$ciphey, $ares or $what, and the message that such a one replies to. It drops "
        "all others at once. It stores no messages and writes none to its log."
    )
    # The order is the one of the promise.
    assert re.findall(r"\$(\w+)", promise) == list(_COMMANDS)
    assert promise in README.replace("`", "")
    for name in ("index.html", "privacy.html"):
        page = (DOCS / name).read_text(encoding="utf-8")
        assert promise in html.unescape(re.sub(r"<[^>]+>", "", page))


def test_the_install_links_ask_for_what_the_code_needs():
    trees = {file.name: ast.parse(file.read_text(encoding="utf-8")) for file in CODE}
    calls = {
        ast.unparse(node.func)
        for tree in trees.values()
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ACTS
    }
    assert calls == {
        "interaction.followup.send",
        # Typed commands
        "message.channel.send",
        "self._request.send",
        "self.channel.send",
    }

    # uhb/typed.py asks for each permission by its name before it uses it. Discord
    # only sends the messages of channels that the bot can view.
    names = {
        getattr(node, "attr", getattr(node, "value", None))
        for node in ast.walk(trees["typed.py"])
        if isinstance(node, ast.Attribute | ast.Constant)
    }
    needed = discord.Permissions(view_channel=True)
    needed.update(**dict.fromkeys(names & discord.Permissions.VALID_FLAGS.keys(), True))
    assert needed == discord.Permissions(
        view_channel=True,
        send_messages=True,
        send_messages_in_threads=True,
        embed_links=True,
        attach_files=True,
        read_message_history=True,
    )

    links = re.findall(r"https://discord\.com/oauth2/authorize[^)\s]+", README)
    links += [link for link in Page("index.html").links if "/oauth2/" in link]
    assert len(links) == 2
    for link in links:
        assert parse_qs(urlsplit(link).query) == {
            "client_id": ["1047524231400923206"],
            "integration_type": ["0"],
            "permissions": [str(needed.value)],
            "scope": ["bot applications.commands"],
        }
