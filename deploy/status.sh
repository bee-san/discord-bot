#!/usr/bin/env bash
# Show whether the bot is online, its version, what it uses and its last lines.
set -uo pipefail

# shellcheck source=deploy/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

systemctl --user show uhb --property ActiveState,SubState,ActiveEnterTimestamp,NRestarts,ExecMainStatus
podman image inspect --format 'Version={{index .Labels "org.opencontainers.image.revision"}}' "$IMAGE:latest"
podman stats --no-stream --format 'Memory={{.MemUsage}} CPU={{.CPUPerc}} Processes={{.PIDs}}' uhb 2>/dev/null
echo
journalctl --user --unit uhb --lines 10 --no-pager
systemctl --user --quiet is-active uhb
