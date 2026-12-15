#!/usr/bin/env bash
set -euo pipefail
cd /opt/shared
status=0
report() {
  file=$(mktemp telemetry/container-stats/release.XXXXXX)
  printf 'shell_release_ok %s\nshell_release_checked_seconds %s\n' "$status" "$(date +%s)" > "$file"
  chmod 644 "$file"
  mv "$file" telemetry/container-stats/release.prom
}
trap report EXIT
python3 operations/release.py --apply
python3 operations/verify-shell.py
status=1
