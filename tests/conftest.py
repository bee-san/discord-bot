import json

import pytest

from uhb import theme
from uhb.errors import UserError


def check_reply(reply):
    """Check that a reply ends with one link to the website, and that it fits.

    `reply` is what the bot gives discord.py. A change of only the buttons is none.
    """
    if embed := reply.get("embed"):
        texts = [embed.description, *(field.value for field in embed.fields)]
        assert texts[-1].endswith(f"\n{theme.WEBSITE_LINE}")
        assert str(embed.to_dict()).count(theme.WEBSITE) == 1
        assert len(embed.title) <= 256
        assert len(embed.description) <= 4096
        assert all(len(field.value) <= 1024 for field in embed.fields)
        assert len(embed) <= 6000
    else:
        assert reply.keys() == {"view"}


class FakeHttp:
    """Answers from a dict. A URL that isn't in it is a 404."""

    def __init__(self, answers=None):
        self.answers = answers or {}
        self.requested = []

    async def get_text(self, url):
        self.requested.append(url)
        answer = self.answers.get(url)
        if isinstance(answer, UserError):
            raise answer
        return answer

    async def get_json(self, url):
        text = await self.get_text(url)
        return None if text is None else json.loads(text)


@pytest.fixture
def http():
    return FakeHttp()


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch, tmp_path):
    """Keep a developer's .env file out of the tests."""
    file = tmp_path / "empty.env"
    file.write_text("")
    monkeypatch.setenv("UHB_ENV_FILE", str(file))
