#!/usr/bin/env bash
# Transient, loopback-only services for the current user session.
set -eu
cd "$(dirname "$0")/.."
for command in worker serve; do
    name="balatro-lab-$command"
    if ! systemctl --user is-active --quiet "$name"; then
        systemd-run --user --collect --unit="$name" --working-directory="$PWD" \
          --property=Restart=on-failure --property=RestartSec=5 --property=Nice=5 \
          --property=MemoryMax=18G --property=CPUQuota=700% \
          "$PWD/.venv/bin/balatro-lab" "$command"
    fi
done
