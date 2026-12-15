#!/usr/bin/env bash
# Run from the project's directory with the same Compose options as the release.
set -euo pipefail
umask 077

if [[ $# != 5 ]]; then
    echo "Usage: $0 SERVICE ROLE DATABASE AGE_RECIPIENTS BACKUP_DIRECTORY" >&2
    exit 2
fi

service=$1
role=$2
database=$3
recipients=$4
destination=$5
if [[ ! "$service" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ ]]; then
    echo "Provide a Compose service name." >&2
    exit 2
fi

command -v age >/dev/null
test -r "$recipients"
test -d "$destination"
docker compose config --quiet
staging=$(mktemp -d "$destination/.$service-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXXXX")
name=${staging##*/}
output="$destination/${name#.}"
trap 'rm -rf -- "$staging"' EXIT
test ! -e "$output"

docker compose exec -T "$service" pg_dump -w --format=custom --username="$role" --dbname="$database" |
    age --encrypt -R "$recipients" -o "$staging/database.dump.age"
docker compose exec -T "$service" pg_dumpall -w --roles-only --username="$role" --database="$database" |
    age --encrypt -R "$recipients" -o "$staging/roles.sql.age"

(
    cd "$staging"
    if command -v sha256sum >/dev/null; then
        sha256sum database.dump.age roles.sql.age > SHA256SUMS
    else
        shasum -a 256 database.dump.age roles.sql.age > SHA256SUMS
    fi
)
mv "$staging" "$output"
trap - EXIT
printf '%s\n' "$output"
