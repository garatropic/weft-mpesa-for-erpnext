set -o pipefail
! grep -q '^[^[:space:]]*[[:space:]]*00000000[[:space:]]' /proc/net/route || exit 1
ls -1 apps > sites/apps.txt
bench set-config -g db_host db
for key in redis_cache redis_queue redis_socketio; do bench set-config -g "$key" redis://redis:6379; done
for key in pause_scheduler mute_emails maintenance_mode; do bench set-config -g "$key" 1 --parse; done
env/bin/python - <<'PY'
import json
config=json.load(open('sites/common_site_config.json'))
assert all(config[key]==1 for key in ('pause_scheduler','mute_emails','maintenance_mode'))
PY
source_site=source.localhost
target=restore.localhost
db=(--db-root-username root --db-root-password smoke-db-only --admin-password smoke-admin-only --mariadb-user-host-login-scope '%')
bench new-site "$source_site" "${db[@]}" --install-app erpnext
bench --site "$source_site" backup
backup=(sites/"$source_site"/private/backups/*database.sql.gz)
test -f "${backup[0]}"
bench new-site "$target" "${db[@]}" --source_sql "$PWD/${backup[0]}"
for site in "$source_site" "$target"; do
  bench --site "$site" list-apps --format text > "/tmp/$site.apps"
  grep -q '^erpnext' "/tmp/$site.apps"
done
diff /tmp/{source,restore}.localhost.apps
echo 'Synthetic restore and version check passed'
