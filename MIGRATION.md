# Migration to discord.py 2.x

The bot was on discord.py 2.1.0, with blocking `requests` calls inside command
callbacks and a prefix `$sync` command. It now runs on discord.py 2.7.1 with
async-safe patterns throughout.

## Version pin

- `requirements.in` pins `discord.py==2.7.1`; `requirements.txt` is the hashed
  lock file (`uv pip compile --universal --python-version 3.11 --generate-hashes`).
- `pyproject.toml` sets the ruff target to Python 3.11 and enables the `ASYNC`
  lint rules, so blocking calls in `async def` are caught by `ruff check`.

## Intents

- Explicit `discord.Intents(guilds=True)` in `uhb/bot.py`. The bot is slash
  commands only, so no privileged intents are requested.
- The old `Intents.default()` + `members` + `message_content` are gone; the
  developer portal no longer needs either privileged intent enabled.

## Startup and cog loading

- `UltimateHackingBot.setup_hook()` is async: it creates the shared
  `HttpClient` (one aiohttp session), `await self.load_extension(...)` for
  `cogs.cryptography` and `cogs.research`, then syncs the command tree.
- `sync_commands()` runs in `setup_hook` instead of `on_ready` with a `synced`
  flag. With `UHB_GUILD_ID` set it copies the global commands to that guild and
  syncs there only (development); otherwise it syncs globally.
- The `$sync` prefix command is removed. `command_prefix=commands.when_mentioned`
  and `help_command=None` remain only because `commands.Bot` requires a prefix.
- `close()` closes the aiohttp session after `super().close()`; SIGINT/SIGTERM
  cancel the run task so shutdown is clean.
- `main()` uses `discord.utils.setup_logging()` and sets the root level from
  `UHB_LOG_LEVEL`; `VoiceClient.warn_nacl` / `warn_dave` are silenced (no voice).

## Commands and APIs

- All six commands (`/ciphey`, `/crack`, `/identify`, `/binaries`, `/tldr`,
  `/revshells`) are `app_commands.command`s with descriptions, `Range`
  arguments, cooldowns and `defer`/`followup` replies. No prefix commands remain.
- `CommandTree` subclass (`tree_cls=CommandTree`) implements `on_error` for
  every failed command: `UserError` text is shown as-is, cooldowns and check
  failures get friendly messages, and unexpected errors are logged with an
  8-character reference that is shown to the user.
- `discord.AllowedMentions.none()` is set on the bot so replies never ping.
- Answers are embeds (`discord.Embed`) with `discord.File` attachments when the
  text is over Discord's 4096-character embed limit.

## Blocking calls removed from the event loop

- `requests` → `aiohttp` through `uhb/http.py`: one shared `ClientSession`, a
  10 s total timeout, a 5 MiB response cap, 404 → `None`, and `UserError`
  messages for timeouts, HTTP errors and unreachable hosts.
- `/identify`: `os.popen("lemmeknow.exe --json " + text)` (shell injection and
  blocking) → `pywhat` and `name_that_hash` as libraries, run in
  `asyncio.to_thread` because the first call compiles patterns.
- `/ciphey`: the dead `api.ciphey.online` HTTP call → the `ciphey` 6 package
  run with `asyncio.create_subprocess_exec`, bounded by a semaphore and killed
  after `SEARCH_SECONDS + 5`; the bot's token is not passed to the child.
- `/binaries`: GTFOBins and LOLBAS JSON are fetched with aiohttp, parsed once
  and cached for a day behind an `asyncio.Lock`; an old list is kept if the
  site is down.
- No `time.sleep`, `requests`, `urllib` or sync subprocess calls remain in
  `uhb/` or `cogs/`. The only sync file read is `config.toml` at startup,
  before the event loop runs.

## Config and errors

- `uhb/config.py` is a typed `Config` dataclass loaded from `config.toml`
  defaults plus environment variables (`DISCORD_TOKEN`, `UHB_HIDDEN_REPLIES`,
  `UHB_LOG_LEVEL`, `UHB_GUILD_ID`, `SHODAN_API_KEY`). Missing or invalid
  settings raise `ConfigError` and exit with code 78 (`EX_CONFIG`).
- The token is no longer printed at startup and is excluded from `repr`.
- `uhb/errors.py` defines `UserError` (shown to the user) and `ConfigError`.

## Verification

- `pytest`: covers `setup_hook` loading both cogs and registering
  all six commands, the error handler, config parsing, HTTP limits, and the
  services. `pytest-asyncio` runs in auto mode.
- `ruff check .` and `ruff format --check .` pass; `python main.py` without a
  token exits 78 with a readable message.
- CI (`.github/workflows/ci.yml`) runs ruff, pytest on Python 3.11 and 3.13,
  and a Docker build that checks the image exits 78 without a token.
