#!/usr/bin/env bash
set -euo pipefail

# Some v15 builds report a failing suite with exit status zero.
# Require a nonempty successful unittest summary as well as a clean exit.
output=$(mktemp)
trap 'rm -f "$output"' EXIT
status=0
bench --site "$1" run-tests --app weft_mpesa >"$output" 2>&1 || status=$?
cat "$output"
if [[ $status -ne 0 ]] || grep -Eq '^(FAILED|ERROR:|FAIL:)' "$output"; then
  exit 1
fi
grep -Eq '^Ran [1-9][0-9]* tests? in ' "$output"
grep -Eq '^OK([ (]|$)' "$output"
