import asyncio
import contextlib

from uhb.tasks import logged_loop


async def stop(loop) -> None:
    loop.cancel()
    task = loop.get_task()
    if task is not None:
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def test_a_failing_loop_logs_and_keeps_running(caplog):
    runs = 0
    done = asyncio.Event()

    @logged_loop(seconds=0.01)
    async def task() -> None:
        nonlocal runs
        runs += 1
        if runs == 1:
            raise ValueError("boom")
        done.set()

    task.start()
    try:
        async with asyncio.timeout(2):
            await done.wait()
    finally:
        await stop(task)

    assert runs >= 2
    assert "Background task" in caplog.text
    assert "ValueError: boom" in caplog.text
    assert "test_a_failing_loop_logs_and_keeps_running" in caplog.text


async def test_a_loop_on_a_cog_gets_the_cog(caplog):
    class Cog:
        def __init__(self) -> None:
            self.runs = 0
            self.done = asyncio.Event()

        @logged_loop(seconds=0.01)
        async def task(self) -> None:
            self.runs += 1
            if self.runs == 1:
                raise RuntimeError("first run")
            self.done.set()

    cog = Cog()
    cog.task.start()
    try:
        async with asyncio.timeout(2):
            await cog.done.wait()
    finally:
        await stop(cog.task)

    assert cog.runs >= 2
    assert "RuntimeError: first run" in caplog.text
