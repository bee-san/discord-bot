# shellcheck shell=bash
# What start.sh, update.sh and status.sh share.
#
# deploy/local.sh is optional and stays out of git. It can set DNS=(address ...),
# the name servers of the bot's network, and define get_token, which writes
# DISCORD_TOKEN to .env and returns 3 if there is no new token.

DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
IMAGE=localhost/uhb
NETWORK=uhb-isolated
SUBNET=10.89.60
UNIT=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/uhb.service
DNS=()

if [[ -f $DIR/deploy/local.sh ]]; then
    # shellcheck source=/dev/null
    source "$DIR/deploy/local.sh"
fi

# Private, link-local and Tailscale addresses go to a gateway that doesn't exist.
make_network() {
    podman network exists "$NETWORK" && return
    local range server options=()
    for range in 10.0.0.0/8 100.64.0.0/10 169.254.0.0/16 172.16.0.0/12 192.168.0.0/16; do
        options+=(--route "$range,$SUBNET.254")
    done
    for server in "${DNS[@]}"; do
        options+=(--dns "$server")
    done
    podman network create --subnet "$SUBNET.0/24" --ip-range "$SUBNET.2-$SUBNET.100" \
        "${options[@]}" "$NETWORK" >/dev/null
}

build_image() {
    podman build --pull=newer --memory 1g --tag "$IMAGE:latest" \
        --label "org.opencontainers.image.revision=$(git -C "$DIR" rev-parse HEAD)" "$DIR"
}

image_id() {
    local name=$1
    podman image inspect --format '{{.Id}}' "$name" 2>/dev/null
}

install_unit() {
    mkdir -p "$(dirname "$UNIT")"
    sed "s|@DIR@|$DIR|g" "$DIR/deploy/uhb.service" >"$UNIT"
    systemctl --user daemon-reload
}

# Restart the bot and wait until Discord has accepted it.
restart_and_wait() {
    local cursor line
    cursor=$(journalctl --user --lines 0 --show-cursor | sed -n 's/^-- cursor: //p')
    systemctl --user reset-failed uhb 2>/dev/null || true
    systemctl --user restart uhb || return 1
    # After several restarts in a row, Discord makes the bot wait for a minute
    # before it takes the list of commands.
    for _ in {1..180}; do
        line=$(journalctl --user --unit uhb --after-cursor "$cursor" --output cat |
            grep --max-count 1 'Running as') || true
        if [[ -n $line ]]; then
            echo "$line"
            return 0
        fi
        # After exit code 78 systemd doesn't try again. After others it does.
        systemctl --user --quiet is-failed uhb && break
        (($(systemctl --user show uhb --property NRestarts --value) >= 3)) && break
        sleep 1
    done
    echo "The bot did not come online. Its last lines:" >&2
    journalctl --user --unit uhb --after-cursor "$cursor" --output cat --lines 15 >&2
    return 1
}
