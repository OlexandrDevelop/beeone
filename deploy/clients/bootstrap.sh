#!/bin/bash
# BeeOne Cloud clients stack (T-2741): common config, assets of the image; the sites are marked for «migrate».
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
# the sites are migrated by the service «migrate» (migrate.sh) while the new backends already serve: until its migration
# is done a site is held by nginx (hold.js; the marker below), the others work (T-2745)
for d in sites/*/; do
    site=$(basename "$d")
    [ -f "sites/$site/site_config.json" ] || continue
    mkdir -p "sites/$site/logs" "sites/$site/private/files" "sites/$site/public/files"
    touch "sites/$site/.beeone_migrating"
done
echo "Ready: BeeOne Cloud clients ($(cat /home/frappe/BEEONE_VERSION 2>/dev/null || echo dev)); the sites are migrated by «migrate»"
