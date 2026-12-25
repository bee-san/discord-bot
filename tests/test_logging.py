import io
import logging

import pytest

from uhb.errors import ConfigError
from uhb.logging_config import setup_logging


@pytest.fixture
def restore_logging():
    """Put the root logger back after a test changes it."""
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level
    discord_level = logging.getLogger("discord").level
    yield
    for handler in list(root.handlers):
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)
    logging.getLogger("discord").setLevel(discord_level)


def test_the_stream_gets_formatted_lines(restore_logging):
    stream = io.StringIO()
    setup_logging("DEBUG", stream=stream)
    logging.getLogger("uhb.test").debug("hello")
    line = stream.getvalue()
    assert line[:4].isdigit()  # starts with the year
    assert "DEBUG" in line
    assert "uhb.test: hello" in line


def test_the_level_filters(restore_logging):
    stream = io.StringIO()
    setup_logging("WARNING", stream=stream)
    logging.getLogger("uhb.test").info("quiet")
    logging.getLogger("uhb.test").warning("loud")
    assert "quiet" not in stream.getvalue()
    assert "loud" in stream.getvalue()


def test_a_file_is_written_and_rotated(restore_logging, tmp_path):
    log_file = tmp_path / "logs" / "uhb.log"
    setup_logging(
        "INFO",
        log_file=log_file,
        max_bytes=200,
        backup_count=2,
        stream=io.StringIO(),
    )
    logger = logging.getLogger("uhb.test")
    for number in range(50):
        logger.info("line %d %s", number, "x" * 20)
    assert log_file.is_file()
    assert (tmp_path / "logs" / "uhb.log.1").is_file()
    assert (tmp_path / "logs" / "uhb.log.2").is_file()
    assert not (tmp_path / "logs" / "uhb.log.3").exists()
    assert "line 49" in log_file.read_text()


def test_a_second_call_replaces_the_handlers(restore_logging):
    first, second = io.StringIO(), io.StringIO()
    setup_logging("INFO", stream=first)
    setup_logging("INFO", stream=second)
    logging.getLogger("uhb.test").info("once")
    assert "once" not in first.getvalue()
    assert second.getvalue().count("once") == 1


def test_an_unwritable_log_file_is_a_config_error(restore_logging, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("")
    with pytest.raises(ConfigError, match="log file"):
        setup_logging("INFO", log_file=blocker / "uhb.log", stream=io.StringIO())
