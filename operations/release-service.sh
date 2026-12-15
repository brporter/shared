#!/usr/bin/env bash
# Run from the reviewed VM project directory with its usual Compose options.
set -euo pipefail

local_image=false
if [[ ${1:-} == --local ]]; then
    local_image=true
    shift
fi

if [[ $# -lt 4 || $3 != -- ]]; then
    echo "Usage: $0 [--local] SERVICE IMAGE@sha256:DIGEST -- SMOKE_COMMAND [ARG...]" >&2
    exit 2
fi

service=$1
expected=$2
shift 3
if [[ ! "$service" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ || ! "$expected" =~ @sha256:[0-9a-f]{64}$ ]]; then
    echo "Provide the Compose service and an image reference pinned by digest." >&2
    exit 2
fi

exec 9>/run/lock/shell-release.lock
if ! flock -n 9; then
    echo "Another VM release holds the release lock." >&2
    exit 1
fi
docker compose config --quiet
docker compose config --format json "$service" |
    python3 -c '
import json
import sys
service, image = sys.argv[1:]
config = json.load(sys.stdin).get("services", {}).get(service, {})
labels = config.get("labels", {})
if config.get("image") != image or str(labels.get("com.centurylinklabs.watchtower.enable")).lower() != "false":
    raise SystemExit("Compose must select the reviewed digest and opt this service out of Watchtower.")
' "$service" "$expected"

if [[ $local_image == false ]]; then
    docker compose pull "$service"
fi
expected_id=$(docker image inspect --format '{{.Id}}' "$expected")
docker compose up -d --pull never --no-deps --wait "$service"
container=$(docker compose ps --status running -q "$service")
if [[ ! "$container" =~ ^[0-9a-f]{12,64}$ ]]; then
    echo "Expected exactly one running container for $service." >&2
    exit 1
fi
actual=$(docker inspect --format '{{.Image}}' "$container")
if [[ "$actual" != "$expected_id" ]]; then
    echo "The running container does not use the reviewed image." >&2
    exit 1
fi
"$@"
