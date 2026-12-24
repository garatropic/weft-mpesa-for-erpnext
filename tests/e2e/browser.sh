#!/usr/bin/env bash
# Drive only fixed synthetic events from the host. No test endpoint in the app.
set -euo pipefail
container=$1
seed=$2
shift 2
control=$(mktemp -d)
browser="$container-browser"
cleanup() {
  docker rm -f "$browser" >/dev/null 2>&1 || true
  rm -f "$control"/{request,response,writing}
  rmdir "$control"
}
trap cleanup EXIT
fixture() {
  docker exec -w /home/frappe/frappe-bench/sites "$container" /home/frappe/frappe-bench/env/bin/python /e2e/fixtures.py "$1" | tail -1 > "$control/writing"
  mv "$control/writing" "$control/response"
}
docker run --name "$browser" --rm --network "container:$container" --shm-size=1g \
  -v "$PWD/tests/e2e:/work:ro" \
  -v "$seed:/seed.json:ro" -v "$control:/control" -w /work mcr.microsoft.com/playwright:v1.58.2-noble \
  node node_modules/@playwright/test/cli.js test --workers=1 --timeout=100000 --reporter=line --output=/tmp/results "$@" &
runner=$!
while kill -0 "$runner" 2>/dev/null; do
  if [[ -s "$control/request" ]]; then
    action=$(cat "$control/request")
    rm -f "$control/request"
    case "$action" in
      invoice|order|bank|pos|refund) fixture "$action" ;;
      *) exit 1 ;;
    esac
  fi
  sleep 0.25
done
wait "$runner"
