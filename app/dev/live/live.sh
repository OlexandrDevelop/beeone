#!/bin/bash
# Live development on the Easypanel stack (general_hive-firm): the site runs the BeeOne checkout /home/dev/projects/BeeOne.
#   live.sh on       containers run the host checkouts; Python reloads by itself, JS/CSS with a page reload
#   live.sh off      back to the code baked into the image (same as after an Easypanel Deploy)
#   live.sh status   which mode is active
#   live.sh migrate  bench migrate + clear-cache (DocType JSON, patches, fixtures)
#   live.sh cache    bench clear-cache (hooks.py, translations, boot)
#   live.sh restart  restart worker/scheduler/websocket (background-job code)
#   live.sh build    bench build --app frappe and beeone_app (after JS/SCSS bundle changes)
#   live.sh apps     install the client apps of the site (beeone-clients) that are not installed yet + migrate
#   live.sh bench …  any bench command for the site
# Client apps (private repo beeone-clients, $CLIENTS): SITE_APPS of the Easypanel env or $CLIENTS/live.apps — mounted from
# the host checkout like core/ and app/, put on PYTHONPATH and into sites/apps.txt.
set -euo pipefail
EP=/etc/easypanel/projects/general/hive-firm/code
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=/home/dev/projects/BeeOne
BEEONE=$REPO/core
P=general_hive-firm
BACKEND=${P}-backend-1
SERVICES=(backend worker scheduler websocket frontend)
# Easypanel source: the old HiveFirm repo (compose files at the root) or the BeeOne repo with Build Path /deploy
DIR=$EP
[ -f "$EP/deploy/docker-compose.yml" ] && DIR=$EP/deploy
ENV_FILE=$DIR/.env
[ -f "$ENV_FILE" ] || ENV_FILE=$EP/.env
SITE=$(sed -n 's/^SITE_NAME=//p' "$ENV_FILE")
CLIENTS=${CLIENTS:-/home/dev/projects/beeone-clients}
APPS=$(sed -n 's/^SITE_APPS=//p' "$ENV_FILE" | tr -d '"')
[ -n "$APPS" ] || APPS=$(grep -v '^#' "$CLIENTS/live.apps" 2>/dev/null | xargs || true)
LIVE_PYTHONPATH=/home/frappe/frappe-bench:/home/frappe/frappe-bench/apps/beeone_app
for a in $APPS; do
  [ -f "$CLIENTS/apps/$a/$a/hooks.py" ] || { echo "no client app $CLIENTS/apps/$a" >&2; exit 1; }
  LIVE_PYTHONPATH+=":/home/frappe/beeone-clients/apps/$a"
done
export LIVE_PYTHONPATH CLIENTS
compose() {
  local files=(-f "$DIR/docker-compose.yml")
  [ -f "$DIR/docker-compose.override.yml" ] && files+=(-f "$DIR/docker-compose.override.yml")
  docker compose -p "$P" --project-directory "$DIR" --env-file "$ENV_FILE" "${files[@]}" "$@"
}
in_bench() { docker exec -w /home/frappe/frappe-bench "$BACKEND" "$@"; }
# the client apps: apps/<a> → the mounted checkout, in sites/apps.txt, their assets linked
link_client_apps() {
  for a in $APPS; do
    for c in backend worker scheduler websocket; do
      docker exec "${P}-$c-1" ln -sfn "/home/frappe/beeone-clients/apps/$a" "/home/frappe/frappe-bench/apps/$a"
    done
    in_bench bash -c "grep -qx '$a' sites/apps.txt || echo '$a' >> sites/apps.txt
      rm -rf sites/assets/$a && ln -s /home/frappe/beeone-clients/apps/$a/$a/public sites/assets/$a"
  done
}
bench_site() { in_bench bench --site "$SITE" "$@"; }
is_live() { docker inspect "$BACKEND" --format '{{range .Mounts}}{{.Source}} {{end}}' 2>/dev/null | grep -q "$REPO/app"; }

case "${1:-status}" in
on)
    # the frappe bundles of the image (same beeone commit) seed the checkout once; later builds write there
    [ -d "$BEEONE/frappe/public/dist" ] || docker cp "$BACKEND:/home/frappe/frappe-bench/sites/assets/frappe/dist" "$BEEONE/frappe/public/dist"
    compose -f "$HERE/compose.live.yml" up -d --no-deps --no-build "${SERVICES[@]}"
    in_bench bash -c 'cd sites/assets && for a in frappe beeone_app; do rm -rf "$a" && ln -s "/home/frappe/frappe-bench/apps/$a/$a/public" "$a"; done'
    link_client_apps
    bench_site set-config -p developer_mode 1
    bench_site clear-cache
    echo "live: https://$SITE runs BeeOne $(git -C "$REPO" rev-parse --short HEAD) with local changes"
    ;;
off)
    compose up -d --no-deps --no-build "${SERVICES[@]}"
    in_bench bash -c 'find sites/assets -maxdepth 1 -type l -delete && cp -a /home/frappe/image-assets/. sites/assets/
      cp /home/frappe/image-apps.txt sites/apps.txt 2>/dev/null || printf "frappe\nbeeone_app\n" > sites/apps.txt'
    bench_site set-config -p developer_mode 0
    bench_site clear-cache
    echo "image mode"
    ;;
status) is_live && echo live || echo image ;;
migrate) bench_site migrate && bench_site clear-cache ;;
cache) bench_site clear-cache ;;
restart) docker restart ${P}-worker-1 ${P}-scheduler-1 ${P}-websocket-1 >/dev/null && echo restarted ;;
build) in_bench bench build --app frappe && in_bench bench build --app beeone_app && bench_site clear-cache ;;
apps)
    link_client_apps
    have=$(bench_site list-apps --format json)
    for a in $APPS; do
      grep -q "\"$a\"" <<<"$have" || bench_site install-app "$a"
    done
    bench_site migrate && bench_site clear-cache
    ;;
bench) shift; bench_site "$@" ;;
*) sed -n '2,14p' "$0"; exit 1 ;;
esac
