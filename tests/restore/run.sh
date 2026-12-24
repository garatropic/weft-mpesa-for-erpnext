#!/usr/bin/env bash
# Use only an internally generated synthetic database. No host backup mounts.
set -euo pipefail
cd "$(dirname "$0")"
case "${1:-}" in v15|v16) ;; *) exit 2 ;; esac
project="weft-restore-$1-$$-$RANDOM"
compose=(docker compose -p "$project" --env-file "../smoke/$1.env" -f ../smoke/compose.yaml)
trap '"${compose[@]}" down --volumes' EXIT
"${compose[@]}" up -d --wait db redis
test "$(docker network inspect "${project}_default" --format '{{.Internal}}')" = true
"${compose[@]}" run --build --rm -T --entrypoint bash smoke -seu < rehearsal.sh
