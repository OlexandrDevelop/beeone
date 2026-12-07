#!/bin/bash
# BeeOne Cloud clients stack (T-2741): common config, assets of the image, migrate of every customer site.
set -euo pipefail
cd /home/frappe/frappe-bench
mkdir -p sites/assets sites/archive
find sites/assets -maxdepth 1 -type l -delete
cp -a /home/frappe/image-assets/. sites/assets/
# the apps of the image: frappe, beeone_app and the client apps built in (CLIENT_APPS)
cp /home/frappe/image-apps.txt sites/apps.txt 2>/dev/null || printf 'frappe\nbeeone_app\n' > sites/apps.txt
# + the client apps of the volume (each updated on its own by the provisioner, T-2742)
mkdir -p /home/frappe/client-apps
./env/bin/python /home/frappe/clients/provisioner.py prepare
bench set-config -g db_host beeone-clients-db
bench set-config -gp db_port 5432
bench set-config -g redis_cache redis://beeone-clients-redis-cache:6379
bench set-config -g redis_queue redis://beeone-clients-redis-queue:6379
bench set-config -g redis_socketio redis://beeone-clients-redis-queue:6379
bench set-config -gp socketio_port 9000
# every site is migrated on its own: a site that fails (e.g. its client app on the new BeeOne) does not stop the others;
# the result is kept in sites/.beeone_migrate.json (the provisioner shows it in /health)
report=sites/.beeone_migrate.json.tmp
echo '{"version": "'"$(cat /home/frappe/BEEONE_VERSION 2>/dev/null || echo dev)"'", "at": "'"$(date -Is)"'", "failed": [' > "$report"
sep=""
for d in sites/*/; do
    site=$(basename "$d")
    [ -f "sites/$site/site_config.json" ] || continue
    mkdir -p "sites/$site/logs" "sites/$site/private/files" "sites/$site/public/files"
    echo "migrate $site"
    if ! bench --site "$site" migrate > "sites/$site/logs/migrate.log" 2>&1; then
        echo "MIGRATE FAILED: $site (sites/$site/logs/migrate.log)" >&2
        tail -5 "sites/$site/logs/migrate.log" >&2
        printf '%s"%s"' "$sep" "$site" >> "$report"
        sep=", "
    fi
done
echo ']}' >> "$report"
mv "$report" sites/.beeone_migrate.json
echo "Ready: BeeOne Cloud clients ($(cat /home/frappe/BEEONE_VERSION 2>/dev/null || echo dev))"
