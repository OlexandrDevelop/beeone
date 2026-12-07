#!/bin/bash
# BeeOne Cloud clients stack (T-2741): common config, assets of the image, migrate of every customer site.
set -euo pipefail
cd /home/frappe/frappe-bench
mkdir -p sites/assets sites/archive
find sites/assets -maxdepth 1 -type l -delete
cp -a /home/frappe/image-assets/. sites/assets/
printf 'frappe\nbeeone_app\n' > sites/apps.txt
bench set-config -g db_host beeone-clients-db
bench set-config -gp db_port 5432
bench set-config -g redis_cache redis://beeone-clients-redis-cache:6379
bench set-config -g redis_queue redis://beeone-clients-redis-queue:6379
bench set-config -g redis_socketio redis://beeone-clients-redis-queue:6379
bench set-config -gp socketio_port 9000
for d in sites/*/; do
    site=$(basename "$d")
    [ -f "sites/$site/site_config.json" ] || continue
    mkdir -p "sites/$site/logs" "sites/$site/private/files" "sites/$site/public/files"
    echo "migrate $site"
    bench --site "$site" migrate || echo "MIGRATE FAILED: $site" >&2
done
echo "Ready: BeeOne Cloud clients ($(cat /home/frappe/BEEONE_VERSION 2>/dev/null || echo dev))"
