#!/usr/bin/env bash
# Bring the bot to the newest main. If it doesn't come online, go back to the
# image and the unit from before.
set -euo pipefail

main() {
    local here old older new unit
    here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
    git -C "$here/.." switch --quiet main
    git -C "$here/.." pull --quiet --ff-only
    # shellcheck source=deploy/lib.sh
    source "$here/lib.sh"

    if [[ ! -f $UNIT ]]; then
        echo "The bot isn't installed yet. Run start.sh." >&2
        return 1
    fi
    unit=$(cat "$UNIT")
    old=$(image_id "$IMAGE:latest") || old=
    older=$(image_id "$IMAGE:previous") || older=
    if [[ -n $old ]]; then
        podman tag "$old" "$IMAGE:previous"
    fi
    build_image
    new=$(image_id "$IMAGE:latest")
    make_network
    install_unit
    if [[ $new == "$old" && $(cat "$UNIT") == "$unit" ]] && systemctl --user --quiet is-active uhb; then
        echo "The bot is up to date."
        return
    fi

    if restart_and_wait; then
        if [[ -n $older && $older != "$old" && $older != "$new" ]]; then
            podman image rm "$older" >/dev/null || true
        fi
        return
    fi
    if [[ -z $old ]]; then
        return 1
    fi
    echo "Going back to the version from before." >&2
    podman tag "$old" "$IMAGE:latest"
    printf '%s\n' "$unit" >"$UNIT"
    systemctl --user daemon-reload
    restart_and_wait || echo "The version from before doesn't come online either." >&2
    return 1
}

main "$@"
exit
