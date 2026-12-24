#!/usr/bin/env bash
set -euo pipefail

site=weft-smoke.localhost

ls -1 apps > sites/apps.txt
bench set-config -g db_host db
bench set-config -g redis_cache redis://redis:6379
bench set-config -g redis_queue redis://redis:6379
bench set-config -g redis_socketio redis://redis:6379

bench new-site "$site" \
  --db-root-username root \
  --db-root-password smoke-db-only \
  --mariadb-user-host-login-scope '%' \
  --admin-password smoke-admin-only \
  --install-app erpnext

bench --site "$site" install-app weft_mpesa
bench --site "$site" migrate

installed_apps=$(bench --site "$site" list-apps --format text)
printf '%s\n' "$installed_apps"
grep -Eq '^weft_mpesa[[:space:]]' <<< "$installed_apps"

bench --site "$site" set-config allow_tests True --parse
bench --site "$site" execute weft_mpesa.tests.setup_site.initialize
bash /home/frappe/test-app.sh "$site"
(cd sites && ../env/bin/python /home/frappe/receipt_race.py)
(cd sites && ../env/bin/python /home/frappe/callback_http.py)

# A repeated install must leave native workflow choices and edited roles intact.
bench --site "$site" install-app weft_mpesa
for pass in 1 2; do
  bench --site "$site" migrate
  (cd sites && ../env/bin/python /home/frappe/receipt_race.py --check-workflows)
done
