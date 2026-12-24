#!/usr/bin/env bash
# Use the clean smoke image and two local revisions. Never mount a working Bench.
set -euo pipefail
case "${1:-}" in v15|v16) ;; *) echo 'Usage: bash tests/upgrade/run.sh v15|v16 BASE_COMMIT' >&2; exit 2;; esac
base=$(git rev-parse --verify --end-of-options "${2:?Supply the earlier revision}^{commit}")
project=weft-upgrade-$1-$$-$RANDOM
compose=(docker compose -p "$project" --env-file "tests/smoke/$1.env" -f tests/smoke/compose.yaml)
trap '"${compose[@]}" down --volumes' EXIT
"${compose[@]}" up -d --wait db redis
test "$(docker network inspect "${project}_default" --format '{{.Internal}}')" = true
git archive "$base" weft_mpesa | "${compose[@]}" run --build --rm -T --entrypoint bash \
  -v "$PWD/tests/upgrade:/home/frappe/upgrade:ro" smoke /home/frappe/upgrade/check.sh
