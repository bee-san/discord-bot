from pathlib import Path

import pytest

from uhb.config import load_config, read_env_file
from uhb.errors import ConfigError

TOKEN = "fake.token.for-tests"


@pytest.fixture
def path(tmp_path):
    file = tmp_path / "config.toml"
    file.write_text('[bot]\ndescription = "Test"\nhidden_replies = true\n')
    return file


def test_defaults_come_from_the_file(path):
    config = load_config({"DISCORD_TOKEN": TOKEN}, path)
    assert config.description == "Test"
    assert config.hidden_replies is True
    assert config.log_level == "INFO"
    assert config.log_file is None
    assert config.log_max_bytes == 5 * 1024 * 1024
    assert config.log_backup_count == 5
    assert config.guild_id is None
    assert config.shodan_api_key is None
    assert config.http_timeout_seconds == 10.0
    assert config.http_max_bytes == 5 * 1024 * 1024
    assert config.ciphey_timeout_seconds == 10
    assert config.ciphey_max_parallel == 2
    assert config.cooldown_seconds == 30.0


def test_log_settings_come_from_the_file(tmp_path):
    file = tmp_path / "config.toml"
    file.write_text(
        '[bot]\nlog_file = "logs/uhb.log"\nlog_max_bytes = 1024\nlog_backup_count = 2\n'
    )
    config = load_config({"DISCORD_TOKEN": TOKEN}, file)
    assert config.log_file == Path("logs/uhb.log")
    assert config.log_max_bytes == 1024
    assert config.log_backup_count == 2


def test_the_environment_wins(path):
    config = load_config(
        {
            "DISCORD_TOKEN": f" {TOKEN}\n",
            "UHB_HIDDEN_REPLIES": "false",
            "UHB_LOG_LEVEL": "debug",
            "UHB_LOG_FILE": "logs/uhb.log",
            "UHB_LOG_MAX_BYTES": "2048",
            "UHB_LOG_BACKUP_COUNT": "0",
            "UHB_GUILD_ID": "42",
            "SHODAN_API_KEY": "key",
            "UHB_HTTP_TIMEOUT": "2.5",
            "UHB_HTTP_MAX_BYTES": "1024",
            "UHB_CIPHEY_TIMEOUT": "30",
            "UHB_CIPHEY_MAX_PARALLEL": "4",
            "UHB_COOLDOWN_SECONDS": "5",
        },
        path,
    )
    assert config.token == TOKEN
    assert config.hidden_replies is False
    assert config.log_level == "DEBUG"
    assert config.log_file == Path("logs/uhb.log")
    assert config.log_max_bytes == 2048
    assert config.log_backup_count == 0
    assert config.guild_id == 42
    assert config.shodan_api_key == "key"
    assert config.http_timeout_seconds == 2.5
    assert config.http_max_bytes == 1024
    assert config.ciphey_timeout_seconds == 30
    assert config.ciphey_max_parallel == 4
    assert config.cooldown_seconds == 5.0


def test_the_repository_config_is_valid():
    assert load_config({"DISCORD_TOKEN": TOKEN}).hidden_replies is False


def test_a_missing_file_is_fine(tmp_path):
    assert load_config({"DISCORD_TOKEN": TOKEN}, tmp_path / "none").token == TOKEN


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({}, "DISCORD_TOKEN"),
        ({"DISCORD_TOKEN": " "}, "DISCORD_TOKEN"),
        ({"DISCORD_TOKEN": "your-token-here"}, "not a Discord bot token"),
        ({"DISCORD_TOKEN": f"Bot {TOKEN}"}, "not a Discord bot token"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_HIDDEN_REPLIES": "maybe"}, "UHB_HIDDEN_REPLIES"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_LOG_LEVEL": "loud"}, "log level"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_LOG_MAX_BYTES": "0"}, "UHB_LOG_MAX_BYTES"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_LOG_MAX_BYTES": "big"}, "UHB_LOG_MAX_BYTES"),
        (
            {"DISCORD_TOKEN": TOKEN, "UHB_LOG_BACKUP_COUNT": "-1"},
            "UHB_LOG_BACKUP_COUNT",
        ),
        (
            {"DISCORD_TOKEN": TOKEN, "UHB_LOG_BACKUP_COUNT": "many"},
            "UHB_LOG_BACKUP_COUNT",
        ),
        ({"DISCORD_TOKEN": TOKEN, "UHB_GUILD_ID": "my server"}, "UHB_GUILD_ID"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_HTTP_TIMEOUT": "fast"}, "UHB_HTTP_TIMEOUT"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_HTTP_TIMEOUT": "0"}, "UHB_HTTP_TIMEOUT"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_HTTP_TIMEOUT": "inf"}, "UHB_HTTP_TIMEOUT"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_HTTP_MAX_BYTES": "1.5"}, "UHB_HTTP_MAX_BYTES"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_HTTP_MAX_BYTES": "0"}, "UHB_HTTP_MAX_BYTES"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_CIPHEY_TIMEOUT": "-1"}, "UHB_CIPHEY_TIMEOUT"),
        ({"DISCORD_TOKEN": TOKEN, "UHB_CIPHEY_TIMEOUT": "1.5"}, "UHB_CIPHEY_TIMEOUT"),
        (
            {"DISCORD_TOKEN": TOKEN, "UHB_CIPHEY_MAX_PARALLEL": "0"},
            "UHB_CIPHEY_MAX_PARALLEL",
        ),
        (
            {"DISCORD_TOKEN": TOKEN, "UHB_COOLDOWN_SECONDS": "soon"},
            "UHB_COOLDOWN_SECONDS",
        ),
    ],
)
def test_mistakes_are_named(path, env, message):
    with pytest.raises(ConfigError, match=message):
        load_config(env, path)


def test_broken_toml_is_named(tmp_path):
    file = tmp_path / "config.toml"
    file.write_text("[bot")
    with pytest.raises(ConfigError, match="not valid TOML"):
        load_config({"DISCORD_TOKEN": TOKEN}, file)


def test_secrets_are_not_in_the_repr(path):
    config = load_config({"DISCORD_TOKEN": TOKEN, "SHODAN_API_KEY": "k3y"}, path)
    assert TOKEN not in repr(config)
    assert "k3y" not in repr(config)


def test_the_env_file_is_read(path, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# a comment\n"
        f"DISCORD_TOKEN={TOKEN}\n"
        "export UHB_LOG_LEVEL=debug\n"
        "UHB_GUILD_ID=42 # my server\n"
        'SHODAN_API_KEY="key with spaces"\n'
    )
    config = load_config({}, path, env_file)
    assert config.token == TOKEN
    assert config.log_level == "DEBUG"
    assert config.guild_id == 42
    assert config.shodan_api_key == "key with spaces"


def test_the_environment_wins_over_the_env_file(path, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(f"DISCORD_TOKEN={TOKEN}\nUHB_LOG_LEVEL=DEBUG\n")
    config = load_config({"UHB_LOG_LEVEL": "WARNING"}, path, env_file)
    assert config.token == TOKEN
    assert config.log_level == "WARNING"


def test_the_env_file_next_to_the_config_is_used(monkeypatch, path, tmp_path):
    monkeypatch.delenv("UHB_ENV_FILE", raising=False)
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    (tmp_path / ".env").write_text(f"DISCORD_TOKEN={TOKEN}\n")
    assert load_config(path=path).token == TOKEN


def test_a_missing_env_file_is_fine(path, tmp_path):
    with pytest.raises(ConfigError, match="DISCORD_TOKEN"):
        load_config({}, path, tmp_path / "none.env")


def test_a_named_env_file_must_exist(monkeypatch, tmp_path):
    monkeypatch.setenv("UHB_ENV_FILE", str(tmp_path / "none.env"))
    with pytest.raises(ConfigError, match="UHB_ENV_FILE"):
        load_config(path=tmp_path / "config.toml")


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("not a setting", "not KEY=VALUE"),
        ("1KEY=x", "not KEY=VALUE"),
        ('KEY="unclosed', "unclosed quote"),
    ],
)
def test_broken_env_lines_are_named(tmp_path, line, message):
    file = tmp_path / ".env"
    file.write_text(f"{line}\n")
    with pytest.raises(ConfigError, match=message):
        read_env_file(file)


def test_a_token_without_its_name_is_not_repeated(tmp_path):
    file = tmp_path / ".env"
    file.write_text(f"# the token\n{TOKEN}\n")
    with pytest.raises(ConfigError) as caught:
        read_env_file(file)
    assert str(caught.value) == ".env line 2 is not KEY=VALUE"
