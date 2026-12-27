# Ultimate Hacking Bot

![Ultimate Hacking Bot](assets/banner.png)

[![Discord](https://img.shields.io/discord/754001738184392704?logo=discord&label=Discord)](https://characterdictionary.tokyo/discord)
[![CI](https://github.com/bee-san/discord-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/bee-san/discord-bot/actions/workflows/ci.yml)

A Discord bot for CTF players and anybody who works in security. Paste a scrambled text, a hash or a token, and the bot works out what it is and solves it. You need not know how it was made.

- **[Add it to your account](https://discord.com/oauth2/authorize?client_id=1047524231400923206&integration_type=1&scope=applications.commands)** to use it in any server, direct message or group chat, also where the bot isn't a member.
- **[Add it to a server](https://discord.com/oauth2/authorize?client_id=1047524231400923206&integration_type=0&permissions=274878024704&scope=bot+applications.commands)** so that everybody there can use it, with `$ciphey` as a message too.

Discord calls the bot `hacking-bot`. To host one yourself, see [Run it](#run-it).

[Website](https://bee-san.github.io/discord-bot/) · [Terms of Service](https://bee-san.github.io/discord-bot/terms.html) · [Privacy Policy](https://bee-san.github.io/discord-bot/privacy.html)

## Commands

| Command | What it does | Example |
| --- | --- | --- |
| `/ciphey` | Decode or decrypt text without knowing how. `crib` is optional: a word that must be in the answer | `/ciphey text:aGVsbG8gdGhlcmUgZnJpZW5k` |
| `/crack` | Look up the password behind a hash in [Weakpass](https://weakpass.com): MD5, NTLM, SHA-1 or SHA-256 | `/crack hash:5f4dcc3b5aa765d61d8327deb882cf99` |
| `/identify` | Find out what a hash or other text could be, such as a key, an address or an ID | `/identify text:2001:db8::1` |
| `/encode` | Write text in Base64, hex, ROT13 or Morse code | `/encode format:Morse text:hello` |
| `/hash` | Hash text with MD5, SHA-1, SHA-256 and SHA-512 | `/hash text:hello` |
| `/jwt` | Read a JSON Web Token without its key. The signature isn't checked | `/jwt token:eyJhbGciOiJub25lIn0.eyJzdWIiOiJiZWUifQ.` |
| `/binaries` | Ways to abuse a binary (GTFOBins and LOLBAS) | `/binaries name:vim` |
| `/tldr` | Short examples for a command line tool, from [tldr-pages](https://github.com/tldr-pages/tldr) | `/tldr command:tar` |
| `/revshells` | Find a reverse shell | `/revshells name:bash` |
| `/help` | Show what this bot can do | `/help` |
| `Decode with Ciphey` | Decode the part of a message that needs it | Right-click a message, then Apps |
| `What is this?` | Name the hashes, keys, addresses and IDs in a message | Right-click a message, then Apps |

[Ciphey](https://github.com/bee-san/Ciphey) decodes. [Name-That-Hash](https://github.com/bee-san/Name-That-Hash) and [pyWhat](https://github.com/bee-san/pyWhat) help it to identify. The lists of binaries are from [GTFOBins](https://gtfobins.org) and [LOLBAS](https://lolbas-project.github.io).

Paste something into `/ciphey`, `/crack` or `/identify`, and it works out what that is. If another command is the next step, the answer has a button for it: **Crack** for a hash, and **Decode** for encoded text. Only the person who asked can press it, for 10 minutes. `/ciphey` also finds and decodes the encoded parts of a longer text, and `/crack` finds the hash in a line such as `admin:5f4dcc3b5aa765d61d8327deb882cf99`.

If Ciphey can take the outer layers off a text but can't read what is inside, the answer is **Partly decoded**: it names the layers and shows what is left. If a token, such as a JWT, doesn't have your `crib` in it, the answer is **Token contents**: what it says all the same. A `crib` of a few letters is in many texts by chance. A text that only the `crib` speaks for is shown as a **Possible answer**, for you to judge.

## Without a slash

Type a command as a message, and the bot replies to it. This works in servers where the bot is a member and in direct messages to it, but not in other places where you use it from your account. Everybody in the channel sees the answer:

| Message | The same as |
| --- | --- |
| `$ciphey <text>` or `$ares <text>` | `/ciphey` |
| `$what <text>` | `/identify` |

To read a message that is already there, reply to it with only `$ciphey` or `$what`.

For this, Discord sends the bot every message in the channels it can see, and every direct message to it. The bot only reads the ones that start with `$ciphey`, `$ares` or `$what`, and the message that such a one replies to. It drops all others at once. It stores no messages and writes none to its log. The answers and limits are those of the slash commands.

## Decode a message

Right-click a message, or long-press it on a phone, and open **Apps**. There is nothing to copy:

- **Decode with Ciphey** decodes the part of the message that needs it: a code block, or else what doesn't look like plain words, or else the whole text. If there are several such parts, you choose one from a list.
- **What is this?** names the hashes, keys, addresses and IDs in the message, with the **Crack** and **Decode** buttons for what comes next.

Only you see the answer. **Share** posts it in the channel with a link to the message. You need the permission to send messages there, and in a server that hasn't installed the bot also the permission Use External Apps.

The menus read the text of a message, its embeds and what it forwards. They don't open attached files.

## What it looks like

A command first shows what it is doing, and the answer then takes the place of that message:

![/ciphey shows DECRYPTING…, then the decoded text and the path to it](docs/ciphey.png)

A hash can't be decoded, so the answer to one has a button that looks it up:

![/ciphey says that the text looks like an MD5 hash and has a Crack button, which leads to its password](docs/crack.png)

Errors say what to do next:

![SIGNAL LOST: the hash is not in the database of Weakpass](docs/error.png)

**What is this?** finds what is in a message:

![What is this? names an MD5 hash and a Base64 text in a message, with the buttons Crack, Decode and Share](docs/message.png)

`/help` lists every command by category:

![/help lists the commands under Crypto and Research](docs/help.png)

These pictures are drawn from the bot's real answers and are not screenshots of Discord.

## Run it

You need Python 3.11 or newer on Linux (x86-64 or ARM64) or an Apple silicon Mac, and a bot token from the [Discord developer portal](https://discord.com/developers/applications).

The commands without a slash need the **Message Content Intent**: turn it on in the portal under **Bot**. Without it, the bot says so in its log, and everything else works. The bot needs neither of the other two privileged intents, so turn those off if they are still on for an old version. In a server, the bot needs the permissions View Channels, Send Messages (and Send Messages in Threads) and Embed Links. Read Message History lets it answer as a reply, and Attach Files lets it send answers that are too long for a message.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env    # then put your token in it
.venv/bin/python main.py
```

The bot reads `.env` from the repository root on start. Variables already set in the environment win over the file.

Or with Docker:

```sh
docker build -t uhb .
docker run --rm --env-file .env uhb
```

### Keep it running on a server

`deploy/` runs the bot as a systemd user service with rootless Podman 5. It needs no root. Clone the repository, put the token in `.env` and use these scripts:

- `deploy/start.sh` builds the image, installs the service, starts it and waits until the bot is online. Run it again after you change `.env`. Once, run `loginctl enable-linger` too, so that the bot starts with the server and not when you log in.
- `deploy/update.sh` brings the bot to the newest `main`. If that version doesn't come online, it goes back to the one from before.
- `deploy/status.sh` shows whether the bot is online, its version, its memory and its last log lines. For the whole log, use `journalctl --user -u uhb`.

People send hostile text to a public bot, so the container gets as little as possible: an unprivileged user without capabilities, a read-only file system with a small `/tmp`, no mounts, no ports, and limits on memory, CPU and processes. Its network reaches the internet, but no private, link-local or Tailscale addresses. `deploy/uhb.service` has the limits and `deploy/lib.sh` the network. If two very large texts need more than the 700 MB together, one of the two searches ends with a message, and the bot goes on.

Settings of one machine go in `deploy/local.sh`, which git ignores. The top of `deploy/lib.sh` says what it can contain.

### Let people install it

A server can install the bot, and so can a person, who then has the commands and the menus in every server and direct message. For the second one, open the bot in the [developer portal](https://discord.com/developers/applications), go to **Installation**, turn on **User Install** next to **Guild Install** under **Installation Contexts**, and give both the scope `applications.commands` under **Default Install Settings** (**Guild Install** also needs `bot`, and the permissions named under [Run it](#run-it)). Then restart the bot. While **User Install** is off, the bot says so in its log, and its commands only work in servers that have installed it.

## Settings

Every setting is read once at start by `uhb/config.py`. The order is: the environment, then `.env`, then the defaults in `config.toml`. An empty value counts as not set. `UHB_ENV_FILE` points at another `.env` file if you keep it somewhere else.

| Variable | Default | Meaning |
| --- | --- | --- |
| `DISCORD_TOKEN` | none | The bot token. Required. Copy it from the Discord developer portal without a `Bot ` prefix. |
| `UHB_HIDDEN_REPLIES` | `false` | `true`: only the person who used a command sees the answer. The answers of the message menus are always hidden, and those to `$ciphey` and `$what` never |
| `UHB_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. discord.py stays at `INFO`, because its `DEBUG` lines contain people's messages |
| `UHB_LOG_FILE` | none | Also write the log to this file, rotated when it reaches `UHB_LOG_MAX_BYTES` |
| `UHB_LOG_MAX_BYTES` | `5242880` | Size at which the log file is rotated, in bytes |
| `UHB_LOG_BACKUP_COUNT` | `5` | Rotated log files to keep; `0` keeps none |
| `UHB_GUILD_ID` | none | Registers the commands in this server only, for development |
| `UHB_HTTP_TIMEOUT` | `10` | Seconds to wait for an answer from GTFOBins, LOLBAS, tldr-pages and Weakpass |
| `UHB_HTTP_MAX_BYTES` | `5242880` | Largest answer to accept from those sites, in bytes |
| `UHB_CIPHEY_TIMEOUT` | `10` | Whole seconds `/ciphey` may search before it gives up |
| `UHB_CIPHEY_MAX_PARALLEL` | `2` | How many texts Ciphey may work on at once, for `/ciphey`, `/crack`, `/identify` and the message menus. Each can use two cores and up to 1 GB of memory |
| `UHB_COOLDOWN_SECONDS` | `30` | The time in which a user can use `/ciphey` 3 times, and `/crack` and `/identify` 5 times each, in seconds. The buttons, the message menus, `$ciphey` and `$what` count too |
| `SHODAN_API_KEY` | none | Not used yet |
| `UHB_ENV_FILE` | `.env` | Path of the `.env` file to read instead of the one next to `config.toml` |

`config.toml` holds the bot's own defaults and is not secret:

| Key | Default | Meaning |
| --- | --- | --- |
| `bot.description` | `Ultimate hacking bot` | Shown in Discord's list of the bot's commands |
| `bot.hidden_replies` | `false` | Same as `UHB_HIDDEN_REPLIES` |
| `bot.log_level` | `INFO` | Same as `UHB_LOG_LEVEL` |
| `bot.log_file` | empty | Same as `UHB_LOG_FILE` |
| `bot.log_max_bytes` | `5242880` | Same as `UHB_LOG_MAX_BYTES` |
| `bot.log_backup_count` | `5` | Same as `UHB_LOG_BACKUP_COUNT` |

The bot checks the settings before it connects. A missing token, a token that doesn't look like one, an unknown log level, a server ID that isn't a number or a limit that isn't a positive number stops it with a message naming the setting, and it exits with code 78. A restart doesn't help then, so with systemd use `RestartPreventExitStatus=78`.

## Work on it

```sh
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/pytest
```

The dependencies are locked with their hashes. After a change, run the commands at the top of `requirements.in`.

The bot registers its commands with Discord at each start, so there is no command for that. Set `UHB_GUILD_ID` to try a new one in one server only.

`uhb/services/` has what the commands do, without any Discord code. `cogs/` connects it to slash commands. `/help` reads the registered commands, so a new one appears by itself, under the name of its cog. Raise `UserError` for anything the user should read. The error handler shows it, and logs everything else as a bug. Nothing may block the event loop: use `uhb/http.py` for requests, and a thread or a process for slow work. Ruff's `ASYNC` rules catch the common mistakes.

What people type is read by `uhb/services/worker.py`, in a process of its own that can be killed and has a limit on its memory. `uhb/services/next_step.py` decides which buttons an answer gets, `uhb/buttons.py` has the buttons, and `uhb/answers.py` has the texts. The menus of a message are in `cogs/cryptography.py` next to the commands: `uhb/messages.py` reads the message, and `uhb/services/message_text.py` picks the part worth decoding. `uhb/typed.py` has the commands without a slash. A `TypedRequest` stands in for the interaction there, so they share the code of the slash commands.

Every command works in servers and in direct messages, for servers and for people who installed the bot. A command that needs a server has to say so with both `@app_commands.allowed_installs(guilds=True, users=False)` and `@app_commands.allowed_contexts(guilds=True, dms=False, private_channels=False)`. `@app_commands.guild_only()` alone isn't enough.

`uhb/theme.py` has the colours, the status lines and the embeds. A command calls `start()`, `result()` and `finish()` from `uhb/replies.py`, and everything it shows gets the same look. An answer without a status goes through `respond()`. All of them add the link to the website as the last line, so don't call `send_message()` yourself.

`docs/` is the website. `.github/workflows/pages.yml` publishes it after each change on `main`, with the icon of `assets/` next to the pages. Tests compare the commands and the drawn answers on it with the real ones, and the install links with what the code needs. After a change to an answer, `.venv/bin/python docs/pictures.py` draws those on the page again. If the bot starts to log, keep or send something else, change `docs/privacy.html` in the same pull request.

`assets/` has the app icon and the banner for the Discord developer portal, each as an SVG source and a PNG. To draw the pictures in this file and the website's preview again after a change to the look, run `.venv/bin/python docs/pictures.py CHROMIUM`, where `CHROMIUM` is the path of a Chromium or Chrome browser.

## Logging and errors

Logging goes through the standard `logging` module (`uhb/logging_config.py` sets up the root logger once at start). Every line has the time, level, module name and message. By default it goes to stderr; set `UHB_LOG_FILE` to also write a rotating file.

Every failed slash command is answered with an embed by `CommandTree.on_error` in `uhb/bot.py`: user errors show their text, cooldowns and missing permissions get a plain message, bad arguments and unknown commands get a hint to try again, and anything unexpected is logged with a full traceback and an 8-character reference that is shown to the user. The error takes the place of the status message, but never of an answer that is already there. What a person typed is not logged, though the traceback of a bug in a slash command can repeat part of it. For a command without a slash, the traceback comes without the text of the error. Exceptions in event listeners are logged by `on_error`.

Background loops should use `@logged_loop(...)` from `uhb/tasks.py` instead of `@tasks.loop(...)`: an exception in the body is logged with its traceback and the loop keeps running, where `discord.ext.tasks` would stop it.

## The bot that was here before

Until December 2026, this repository had a bot written in Rust, with `$ares`, `$ciphey` and `$what`. Its code is on the branch [`old-rust-bot`](https://github.com/bee-san/discord-bot/tree/old-rust-bot). The bot of today comes from [Ultimate-hacking-bot](https://github.com/bee-san/Ultimate-hacking-bot), with its history.

## Licence

[GPL-3.0](LICENSE). The website's font is Fredoka, under the [SIL Open Font License](docs/fredoka-OFL.txt).
