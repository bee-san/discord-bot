"""Logging setup: one formatted stream, plus an optional rotating file.

Every module uses the standard ``logging`` module and a module-level
``logger = logging.getLogger(__name__)``. This module configures the root
logger once at start, so all of those loggers share the same format and
destination.
"""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TextIO

from uhb.errors import ConfigError

# The format has the time, the level, the logger's name and the message. The
# logger name is the module path (uhb.bot, uhb.http, cogs.research...), which
# tells where a line came from without a traceback.
FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Marks the handlers this module added, so a second call replaces them instead
# of stacking duplicates (tests call setup_logging more than once).
_OURS = "_uhb_logging_handler"


def setup_logging(
    level: str = "INFO",
    *,
    log_file: Path | None = None,
    max_bytes: int = 5 * 1024 * 1024,
    backup_count: int = 5,
    stream: TextIO | None = None,
) -> None:
    """Send the bot's logs to stderr, and to a rotating file if asked.

    The level is the name of a standard level ("DEBUG", "INFO"...). With a
    log_file, the file is rotated when it reaches max_bytes and backup_count
    old files are kept (0 keeps none, so the file is truncated instead).
    """
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _OURS, False):
            root.removeHandler(handler)
            handler.close()

    formatter = logging.Formatter(FORMAT, datefmt=DATE_FORMAT)

    console = logging.StreamHandler(stream if stream is not None else sys.stderr)
    console.setFormatter(formatter)
    setattr(console, _OURS, True)
    root.addHandler(console)

    if log_file is not None:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_file,
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
        except OSError as error:
            raise ConfigError(
                f"Could not open the log file {log_file}: {error}"
            ) from error
        file_handler.setFormatter(formatter)
        setattr(file_handler, _OURS, True)
        root.addHandler(file_handler)

    root.setLevel(level)
    # discord.py's own logger inherits the root level, but its DEBUG output is
    # very loud (every gateway frame). Keep it at INFO unless DEBUG was asked
    # for explicitly.
    if level != "DEBUG":
        logging.getLogger("discord").setLevel(logging.INFO)
