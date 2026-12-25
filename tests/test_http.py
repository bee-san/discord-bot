import asyncio

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from uhb import http as uhb_http
from uhb.errors import UserError


async def hello(request):
    return web.Response(text=request.headers["User-Agent"])


async def data(request):
    return web.Response(text='{"a": 1}')


async def broken(request):
    return web.Response(status=503)


async def slow(request):
    await asyncio.sleep(5)


@pytest.fixture
async def url():
    app = web.Application()
    for handler in (hello, data, broken, slow):
        app.router.add_get(f"/{handler.__name__}", handler)
    async with TestServer(app) as server:
        yield str(server.make_url("/"))


@pytest.fixture
async def client():
    client = uhb_http.HttpClient(timeout=0.3)
    yield client
    await client.close()


async def test_text_and_json(client, url):
    assert "UltimateHackingBot" in await client.get_text(url + "hello")
    assert await client.get_json(url + "data") == {"a": 1}


async def test_404_is_none(client, url):
    assert await client.get_text(url + "nothing") is None
    assert await client.get_json(url + "nothing") is None


@pytest.mark.parametrize(
    ("path", "message"),
    [("broken", "HTTP 503"), ("slow", "too long"), ("hello", "Could not read")],
)
async def test_failures_are_readable(client, url, path, message):
    with pytest.raises(UserError, match=message):
        await client.get_json(url + path)


async def test_big_answers_are_refused(url):
    client = uhb_http.HttpClient(max_bytes=4)
    try:
        with pytest.raises(UserError, match="too big"):
            await client.get_text(url + "hello")
    finally:
        await client.close()


async def test_unreachable_server(client):
    with pytest.raises(UserError, match="Could not reach"):
        await client.get_text("http://127.0.0.1:1/")


async def test_what_was_asked_is_not_logged(client, url, caplog):
    with pytest.raises(UserError):
        await client.get_text(url + "broken?hash=5f4dcc3b")
    assert "HTTP 503" in caplog.text
    assert "5f4dcc3b" not in caplog.text
