#!/usr/bin/env bash
set -euo pipefail
site=weft-smoke.localhost
app=apps/weft_mpesa
test -d "$app/.git"
mkdir /tmp/previous
tar -xf - -C /tmp/previous
mv "$app/weft_mpesa" /tmp/candidate
mv /tmp/previous/weft_mpesa "$app/"
# Reuse smoke setup through the fixture initialization, before its test suite.
sed '/^bash .*test-app/,$d' /home/frappe/check-site.sh | bash -e
(cd sites && ../env/bin/python /home/frappe/upgrade/fixture.py seed)
bench --site "$site" backup
mv "$app/weft_mpesa" /tmp/baseline
mv /tmp/candidate "$app/weft_mpesa"
bench --site "$site" migrate
(cd sites && ../env/bin/python /home/frappe/upgrade/fixture.py verify)
bench --site "$site" list-apps

# Roll back code and database together on a separate, isolated synthetic site.
mv "$app/weft_mpesa" /tmp/candidate
mv /tmp/baseline "$app/weft_mpesa"
backup=(sites/"$site"/private/backups/*database.sql.gz)
test -f "${backup[0]}"
bench new-site rollback.localhost --db-root-username root --db-root-password smoke-db-only \
  --admin-password smoke-admin-only --mariadb-user-host-login-scope '%' \
  --source_sql "$PWD/${backup[0]}"
env/bin/python - <<'PY'
import json
from pathlib import Path

source = Path("sites/weft-smoke.localhost/site_config.json")
target = Path("sites/rollback.localhost/site_config.json")
config = json.loads(target.read_text())
config.update(encryption_key=json.loads(source.read_text())["encryption_key"],
              allow_tests=True, pause_scheduler=True, mute_emails=True)
target.write_text(json.dumps(config))
PY
(cd sites && ../env/bin/python /home/frappe/upgrade/fixture.py rollback)
