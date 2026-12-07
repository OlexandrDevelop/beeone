#!/bin/bash
# Idempotent: first run creates the site and installs beeone_app; every run migrates.
set -euo pipefail
cd /home/frappe/frappe-bench
: "${SITE_NAME:?Set SITE_NAME}" "${DB_ROOT_PASSWORD:?Set DB_ROOT_PASSWORD}" "${ADMIN_PASSWORD:?Set ADMIN_PASSWORD}"
[[ "$SITE_NAME" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]] || { echo 'Invalid SITE_NAME' >&2; exit 1; }
mkdir -p sites/assets
# bench build creates absolute symlinks into the build container; nginx uses an independent image.
# Replace only those links, never uploaded site files.
find sites/assets -maxdepth 1 -type l -delete
cp -a /home/frappe/image-assets/. sites/assets/
# the apps of the image: frappe, beeone_app and the client apps built in (CLIENT_APPS)
cp /home/frappe/image-apps.txt sites/apps.txt 2>/dev/null || printf 'frappe\nbeeone_app\n' > sites/apps.txt
bench set-config -g db_host db
bench set-config -gp db_port 5432
bench set-config -g redis_cache redis://redis-cache:6379
bench set-config -g redis_queue redis://redis-queue:6379
bench set-config -g redis_socketio redis://redis-queue:6379
bench set-config -gp socketio_port 9000
# a site restored from a backup may lack its log and file directories
[ -f "sites/$SITE_NAME/site_config.json" ] && mkdir -p "sites/$SITE_NAME/logs" "sites/$SITE_NAME/private/files" "sites/$SITE_NAME/public/files"
# a site made before the app was renamed (T-2726): convert it before anything loads the apps
if [ -f "sites/$SITE_NAME/site_config.json" ] && grep -q '"hivefirm"' "sites/$SITE_NAME/site_config.json"; then
    (cd sites && ../env/bin/python -m beeone_app.rename_site "$SITE_NAME")
    ./env/bin/python -c "import json, redis; redis.from_url(json.load(open('sites/common_site_config.json'))['redis_cache']).flushall()"
fi
if [ ! -f "sites/$SITE_NAME/site_config.json" ]; then
    bench new-site "$SITE_NAME" --db-type postgres --db-host db --db-port 5432 \
        --db-root-username postgres --db-root-password "$DB_ROOT_PASSWORD" \
        --admin-password "$ADMIN_PASSWORD"
fi
if ! bench --site "$SITE_NAME" list-apps --format json | python -c 'import json,os,sys; sys.exit("beeone_app" not in json.load(sys.stdin).get(os.environ["SITE_NAME"], []))'; then
    bench --site "$SITE_NAME" install-app beeone_app
fi
# the client apps of this site (SITE_APPS, built into the image by CLIENT_APPS): installed once, then migrated with the rest
for app in ${SITE_APPS:-}; do
    grep -qx "$app" sites/apps.txt || { echo "SITE_APPS: $app is not in the image (CLIENT_APPS)" >&2; exit 1; }
    if ! bench --site "$SITE_NAME" list-apps --format json | APP=$app python -c 'import json,os,sys; sys.exit(os.environ["APP"] not in json.load(sys.stdin).get(os.environ["SITE_NAME"], []))'; then
        bench --site "$SITE_NAME" install-app "$app"
    fi
done
bench --site "$SITE_NAME" migrate
# the stock setup wizard is completed without questions; the site is fixed to Ukrainian
bench --site "$SITE_NAME" beeone prepare-site --language "${SITE_LANGUAGE:-uk}" \
    --country "${SITE_COUNTRY:-Ukraine}" --time-zone "${SITE_TIME_ZONE:-Europe/Kyiv}" --currency "${SITE_CURRENCY:-UAH}"
bench --site "$SITE_NAME" enable-scheduler
bench --site "$SITE_NAME" set-maintenance-mode off
echo "Ready: $SITE_NAME (BeeOne $(cat /home/frappe/BEEONE_VERSION 2>/dev/null || echo dev))"
