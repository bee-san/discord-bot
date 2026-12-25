#!/usr/bin/env bash
# Install the bot as a systemd user service, start it and wait until it is online.
# Run it again after a change of the token.
set -euo pipefail

main() {
    # shellcheck source=deploy/lib.sh
    source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

    local code=0
    if declare -F get_token >/dev/null; then
        get_token || code=$?
    fi
    if ((code != 0 && code != 3)); then
        exit "$code"
    fi
    if ! grep -q '^DISCORD_TOKEN=.' "$DIR/.env" 2>/dev/null; then
        echo "Put DISCORD_TOKEN in $DIR/.env first. See .env.example." >&2
        exit 3
    fi
    chmod 600 "$DIR/.env"
    if ((code == 3)); then
        echo "The bot uses the token that is already in .env."
    fi

    make_network
    podman image exists "$IMAGE:latest" || build_image
    install_unit
    systemctl --user --quiet enable uhb
    restart_and_wait
}

main "$@"
exit
