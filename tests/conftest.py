import json

import pytest

from uhb.errors import UserError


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
