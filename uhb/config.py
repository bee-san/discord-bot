"""Settings: defaults from config.toml, then .env, then the environment.

Secrets are only read from the environment or .env, so they can't end up in
config.toml. Every setting the bot reads goes through this module.
"""

import logging
import math
import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from uhb.errors import ConfigError

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config.toml"

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}
_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# A bot token is three dot-separated parts: the user ID, a timestamp and a
# signature. Checking the shape catches a pasted "Bot " prefix or a placeholder.
_TOKEN = re.compile(r"[^\s.]+\.[^\s.]+\.[^\s.]+")


@dataclass(frozen=True)
class Config:
    # repr=False keeps the secrets out of logs and tracebacks.
    token: str = field(repr=False)
    description: str = "Ultimate hacking bot"
    hidden_replies: bool = False
    log_level: str = "INFO"
    log_file: Path | None = None
    log_max_bytes: int = 5 * 1024 * 1024
    log_backup_count: int = 5
    guild_id: int | None = None
    shodan_api_key: str | None = field(default=None, repr=False)
    http_timeout_seconds: float = 10.0
    http_max_bytes: int = 5 * 1024 * 1024
    ciphey_timeout_seconds: int = 10
    ciphey_max_parallel: int = 2
    cooldown_seconds: float = 30.0


def load_config(
    env: Mapping[str, str] | None = None,
    path: Path = DEFAULT_PATH,
    env_file: Path | None = None,
) -> Config:
    """Read the settings. An empty environment variable counts as not set.

    The environment wins over the .env file, which wins over config.toml. When
    env is None the process environment is used and the .env file next to
    config.toml is read, unless UHB_ENV_FILE names another file.
    """
    if env is None:
        env = os.environ
        if env_file is None:
            named = env.get("UHB_ENV_FILE", "").strip()
            if named:
                env_file = Path(named)
                if not env_file.is_file():
                    raise ConfigError(
                        f"UHB_ENV_FILE points at {named}, which does not exist."
                    )
            else:
                env_file = path.parent / ".env"
    if env_file is not None:
        env = {**read_env_file(env_file), **env}
    env = {name: value.strip() for name, value in env.items() if value.strip()}

    try:
        settings = tomllib.loads(path.read_text(encoding="utf-8")).get("bot", {})
    except FileNotFoundError:
        settings = {}
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path.name} is not valid TOML: {error}") from error

    token = env.get("DISCORD_TOKEN")
    if token is None:
        raise ConfigError("DISCORD_TOKEN is not set. See .env.example.")
    if not _TOKEN.fullmatch(token):
        raise ConfigError(
            "DISCORD_TOKEN is not a Discord bot token. Copy it from the developer "
            "portal without a 'Bot ' prefix. See .env.example."
        )

    return Config(
        token=token,
        description=str(settings.get("description", Config.description)),
        hidden_replies=_boolean(
            "UHB_HIDDEN_REPLIES",
            env.get("UHB_HIDDEN_REPLIES", settings.get("hidden_replies", False)),
        ),
        log_level=_log_level(
            env.get("UHB_LOG_LEVEL", settings.get("log_level", Config.log_level))
        ),
        log_file=_log_file(env.get("UHB_LOG_FILE", settings.get("log_file"))),
        log_max_bytes=_positive_int(
            "UHB_LOG_MAX_BYTES",
            env.get(
                "UHB_LOG_MAX_BYTES", settings.get("log_max_bytes", Config.log_max_bytes)
            ),
        ),
        log_backup_count=_non_negative_int(
            "UHB_LOG_BACKUP_COUNT",
            env.get(
                "UHB_LOG_BACKUP_COUNT",
                settings.get("log_backup_count", Config.log_backup_count),
            ),
        ),
        guild_id=_guild_id(env.get("UHB_GUILD_ID")),
        shodan_api_key=env.get("SHODAN_API_KEY"),
        http_timeout_seconds=_positive_float(
            "UHB_HTTP_TIMEOUT",
            env.get("UHB_HTTP_TIMEOUT", Config.http_timeout_seconds),
        ),
        http_max_bytes=_positive_int(
            "UHB_HTTP_MAX_BYTES",
            env.get("UHB_HTTP_MAX_BYTES", Config.http_max_bytes),
        ),
        ciphey_timeout_seconds=_positive_int(
            "UHB_CIPHEY_TIMEOUT",
            env.get("UHB_CIPHEY_TIMEOUT", Config.ciphey_timeout_seconds),
        ),
        ciphey_max_parallel=_positive_int(
            "UHB_CIPHEY_MAX_PARALLEL",
            env.get("UHB_CIPHEY_MAX_PARALLEL", Config.ciphey_max_parallel),
        ),
        cooldown_seconds=_positive_float(
            "UHB_COOLDOWN_SECONDS",
            env.get("UHB_COOLDOWN_SECONDS", Config.cooldown_seconds),
        ),
    )


def read_env_file(path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines from a .env file. A missing file is empty."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as error:
        raise ConfigError(f"Could not read {path}: {error}") from error

    values: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line.removeprefix("export ").lstrip()
        name, separator, value = line.partition("=")
        name = name.strip()
        if not separator or not _KEY.fullmatch(name):
            # The line itself could be a token without its name.
            raise ConfigError(f"{path.name} line {number} is not KEY=VALUE")
        values[name] = _unquote(value.strip(), path, number)
    return values


def _unquote(value: str, path: Path, number: int) -> str:
    if value[:1] in {"'", '"'}:
        quote = value[0]
        if len(value) < 2 or value[-1] != quote:
            raise ConfigError(f"{path.name} line {number} has an unclosed quote")
        inner = value[1:-1]
        if quote == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner
    # An unquoted value ends at a comment: KEY=value # why.
    return value.split(" #", 1)[0].rstrip()


def _boolean(name: str, value: object) -> bool:
    text = str(value).lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    raise ConfigError(f"{name} must be true or false, not {value!r}")


def _log_level(value: object) -> str:
    level = str(value).upper()
    if level not in logging.getLevelNamesMapping():
        raise ConfigError(f"Unknown log level {value!r}")
    return level


def _log_file(value: object) -> Path | None:
    if value is None:
        return None
    text = str(value).strip()
    return Path(text) if text else None


def _guild_id(value: str | None) -> int | None:
    if value is None:
        return None
    if not value.isdecimal():
        raise ConfigError(f"UHB_GUILD_ID must be a server ID, not {value!r}")
    return int(value)


def _positive_float(name: str, value: object) -> float:
    try:
        number = float(str(value))
    except ValueError:
        raise ConfigError(f"{name} must be a number, not {value!r}") from None
    if not number > 0 or math.isinf(number):
        raise ConfigError(f"{name} must be greater than 0, not {value!r}")
    return number


def _positive_int(name: str, value: object) -> int:
    text = str(value)
    if not text.isdecimal() or int(text) <= 0:
        raise ConfigError(f"{name} must be a whole number above 0, not {value!r}")
    return int(text)


def _non_negative_int(name: str, value: object) -> int:
    text = str(value)
    if not text.isdecimal():
        raise ConfigError(f"{name} must be a whole number, not {value!r}")
    return int(text)
