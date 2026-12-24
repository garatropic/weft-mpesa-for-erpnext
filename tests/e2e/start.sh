#!/usr/bin/env bash
set -euo pipefail
sed '/^bash .*test-app/,$d' /home/frappe/check-site.sh | bash -e
[ -d sites/assets ] || ln -s "$PWD/assets" sites/assets
ln -sfn "$PWD/apps/weft_mpesa/weft_mpesa/public" sites/assets/weft_mpesa
cd sites
exec /home/frappe/frappe-bench/env/bin/python /e2e/serve.py
