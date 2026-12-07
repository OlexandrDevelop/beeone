#!/bin/bash
# BeeOne Cloud (T-2745): the sites marked by init (sites/<site>/.beeone_migrating) are migrated, MIGRATE_PARALLEL at a
# time, while the new backends serve the others. nginx holds the requests of a marked site (hold.js) until its marker is
# removed — after its migration, failed or not (a failure is reported, the site is not held forever).
# Report: sites/.beeone_migrate.json (GET /health of the provisioner, the page «BeeOne Cloud» of the admin).
set -uo pipefail
cd /home/frappe/frappe-bench
PARALLEL=${MIGRATE_PARALLEL:-3}
RESULTS=$(mktemp -d)
# a pool site without its ready marker is unfinished (the provisioner drops it): not migrated
for m in sites/pool-*/.beeone_migrating; do
    [ -e "$m" ] && [ ! -e "$(dirname "$m")/.beeone_pool_ready" ] && rm -f "$m"
done
mapfile -t sites < <(for m in sites/*/.beeone_migrating; do [ -e "$m" ] && basename "$(dirname "$m")"; done)
# whatever happens, no site stays held
trap 'for s in "${sites[@]}"; do rm -f "sites/$s/.beeone_migrating"; done' EXIT

migrate_one() {
    local site=$1 started=$SECONDS
    if bench --site "$site" migrate > "sites/$site/logs/migrate.log" 2>&1; then
        echo ok > "$RESULTS/$site"
    else
        echo failed > "$RESULTS/$site"
        echo "MIGRATE FAILED: $site (sites/$site/logs/migrate.log)" >&2
        tail -5 "sites/$site/logs/migrate.log" >&2
    fi
    rm -f "sites/$site/.beeone_migrating"
    echo "migrated $site in $((SECONDS - started)) s: $(cat "$RESULTS/$site")"
}
export -f migrate_one
export RESULTS

# the customer sites first, the ready sites of the pool last
printf '%s\n' "${sites[@]}" | sort -t- -k1,1 | awk '/^pool-/{p[NR]=$0; next} {print} END{for (i in p) print p[i]}' \
    | xargs -r -P "$PARALLEL" -I{} bash -c 'migrate_one "$@"' _ {}

failed=$(cd "$RESULTS" && grep -l failed -- * 2>/dev/null | sed 's/.*/"&"/' | paste -sd, -)
echo "{\"version\": \"$(cat /home/frappe/BEEONE_VERSION 2>/dev/null || echo dev)\", \"at\": \"$(date -Is)\", \"failed\": [${failed}]}" \
    > sites/.beeone_migrate.json.tmp && mv sites/.beeone_migrate.json.tmp sites/.beeone_migrate.json
rm -rf "$RESULTS"
echo "Migrated ${#sites[@]} sites; failed: [${failed}]"
