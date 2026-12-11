#!/usr/bin/env bash
set -euo pipefail

DATA_DIR=/home/frappe/data
BENCH_DIR=$DATA_DIR/frappe-bench
BEEONE_MOUNT=/home/frappe/beeone_src
APP_SRC=/home/frappe/app_src

[ -d "/home/frappe/.nvm/current/bin" ] && export PATH="/home/frappe/.nvm/current/bin:$PATH"

if [ ! -w "$DATA_DIR" ]; then
  sudo chown frappe:frappe "$DATA_DIR" 2>/dev/null || true
fi
for d in /shared-cache/uv /shared-cache/pip /shared-cache/yarn; do
  if [ -d "$d" ] && [ ! -w "$d" ]; then
    sudo chown frappe:frappe "$d" 2>/dev/null || true
  fi
done

if [ ! -f "$BEEONE_MOUNT/frappe/__init__.py" ] || ! grep -q '^beeone_version = ' "$BEEONE_MOUNT/frappe/__init__.py"; then
  echo "BEEONE_SRC must point to a beeone checkout" >&2
  exit 1
fi
if [ ! -d "$BENCH_DIR/apps/frappe" ]; then
  cd "$DATA_DIR"
  bench init --skip-redis-config-generation --frappe-path "$BEEONE_MOUNT" frappe-bench
fi
cd "$BENCH_DIR"
export FRAPPE_BENCH_ROOT="$BENCH_DIR"
./env/bin/python -c 'import frappe; assert hasattr(frappe, "beeone_version")'

bench set-config -g db_host postgres
bench set-config -g redis_cache redis://redis-cache:6379
bench set-config -g redis_queue redis://redis-queue:6379
bench set-config -g redis_socketio redis://redis-queue:6379
bench set-config -g developer_mode 1
bench set-config -g socketio_port "$SOCKETIO_PORT"

# "bench watch" (esbuild --watch) costs ~1-1.3 GB RAM per stack and tests/e2e do not need it: it is started only with
# HF_WATCH=1. Assets are built once below (and by "dev/stack.sh use").
cat > Procfile <<'PROC'
web: bench serve --port 8000
socketio: node apps/frappe/socketio.js
schedule: bench schedule
worker: bench worker 1>> logs/worker.log 2>> logs/worker.error.log
PROC
if [ "${HF_WATCH:-}" = "1" ]; then
  echo 'watch: bench watch' >> Procfile
fi

# 4. Mount beeone_app app editable: pip install -e
if [ -n "${HF_PERSISTENT:-}" ]; then
  # Persistent stack: the app code is a symlink on the bench volume that
  # "dev/stack.sh use" repoints to another worktree (mounted under
  # HF_WORKTREES_ROOT), so the containers are never recreated.
  APP_SRC=$DATA_DIR/beeone-current
  [ -L "$APP_SRC" ] || ln -s "$HF_INITIAL_SRC" "$APP_SRC"
  if [ ! -f "$APP_SRC/beeone_app/hooks.py" ] && [ -f "${HF_INITIAL_SRC:-}/beeone_app/hooks.py" ]; then
    ln -sfn "$HF_INITIAL_SRC" "$APP_SRC"
  fi
  while [ ! -f "$APP_SRC/beeone_app/hooks.py" ]; do
    touch "$DATA_DIR/.parked"
    echo "Active code $(readlink "$APP_SRC") is gone; run 'dev/stack.sh use <worktree>'" >&2
    sleep 5
  done
  rm -f "$DATA_DIR/.parked"
  # apps/beeone_app and the editable install (beeone_app.pth) point at the stable symlink, not at the worktree;
  # a bench of the app under its old name «hivefirm» is converted
  bash /dev-scripts/bench-app.sh "$APP_SRC"
else
  [ -e apps/beeone_app ] || ln -s "$APP_SRC" apps/beeone_app
  ./env/bin/pip install -q -e apps/beeone_app
fi

# 5. Site on PostgreSQL with beeone_app app
if [ ! -d "sites/$SITE_NAME" ]; then
  bench new-site "$SITE_NAME" \
    --db-type postgres \
    --db-host postgres \
    --db-root-username postgres \
    --db-root-password "$DB_ROOT_PASSWORD" \
    --admin-password "$ADMIN_PASSWORD"

  [ -z "$(tail -c1 sites/apps.txt)" ] || echo >> sites/apps.txt
  grep -qx beeone_app sites/apps.txt || echo beeone_app >> sites/apps.txt

  bench --site "$SITE_NAME" install-app beeone_app
  bench --site "$SITE_NAME" set-config allow_tests 1
  bench --site "$SITE_NAME" set-config developer_mode 1
  bench --site "$SITE_NAME" set-config host_name "http://localhost:${WEB_PORT}"
  bench use "$SITE_NAME"
fi
bench --site "$SITE_NAME" migrate

# Without watch the desk e2e runs on these assets: a failed build must be visible (stderr), but must not stop the stack.
bench build --app beeone_app || echo "WARNING: bench build --app beeone_app failed (exit $?): the assets may be stale or missing" >&2
exec bench start
