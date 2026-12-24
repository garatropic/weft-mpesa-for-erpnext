#!/usr/bin/env bash
# One fresh project per invocation. No published ports, live credentials or provider traffic.
set -euo pipefail
cd "$(dirname "$0")/../.."
case "${1:-}" in
  v15|v16) version=$1; shift ;;
  *) echo 'Usage: bash tests/e2e/run.sh v15|v16 [Playwright options]' >&2; exit 2 ;;
esac

project="weft-desk-${version}-$$-$RANDOM"
container="$project-site"
compose=(docker compose -p "$project" --env-file "tests/smoke/$version.env" -f tests/smoke/compose.yaml)
work=$(mktemp -d)
cleanup() {
  docker rm -f "$container" >/dev/null 2>&1 || true
  "${compose[@]}" down --volumes --remove-orphans
  rm -f "$work/seed.json"
  rmdir "$work"
}
trap cleanup EXIT
test -f tests/e2e/node_modules/@playwright/test/cli.js || {
  echo 'Run npm ci --prefix tests/e2e --ignore-scripts first.' >&2
  exit 1
}
"${compose[@]}" run --build -d --name "$container" -v "$PWD/tests/e2e:/e2e:ro" \
  --entrypoint bash smoke /e2e/start.sh
for ((i=0; i<180; i++)); do
  if docker exec "$container" bash -c 'exec 3<>/dev/tcp/127.0.0.1/8000' 2>/dev/null; then
    docker exec -w /home/frappe/frappe-bench/sites "$container" \
      /home/frappe/frappe-bench/env/bin/python /e2e/fixtures.py seed | tail -1 > "$work/seed.json"
    bash tests/e2e/browser.sh "$container" "$work/seed.json" "$@"
    exit 0
  fi
  [[ $(docker inspect -f '{{.State.Running}}' "$container") == true ]] || break
  sleep 2
done
echo "Desk did not start on $version" >&2
docker logs --tail 25 "$container" >&2
exit 1
