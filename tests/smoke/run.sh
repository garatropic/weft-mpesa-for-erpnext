#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
  v15|v16) version=$1 ;;
  *) printf 'Usage: bash tests/smoke/run.sh v15|v16\n' >&2; exit 2 ;;
esac

smoke_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
project="weft-mpesa-smoke-${version}-$$-${RANDOM}"
compose=(docker compose --project-name "$project" --env-file "$smoke_dir/$version.env" --file "$smoke_dir/compose.yaml")

cleanup() {
  "${compose[@]}" down --volumes --remove-orphans
}
trap cleanup EXIT

"${compose[@]}" run --build --rm --no-TTY smoke
