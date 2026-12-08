#!/usr/bin/env bash
# Inside the frappe container of a persistent stack: the bench runs the app through the stable link <link>
# (/home/frappe/data/beeone-current), never through the worktree it points to, so that "dev/stack.sh use" switches the
# code by repointing the link. "pip install -e" resolves the link and writes the worktree path into beeone_app.pth (on
# 2026-12-08 pool1 kept importing beeone_app from a deleted worktree, F-362): the .pth is rewritten to the link and the
# import is checked. A bench of the app under its old name «hivefirm» (T-2726) is converted to beeone_app (apps.txt,
# site_config and database of every site, then the cache is flushed).
# Run by dev/entrypoint.sh before migrate and by dev/stack.sh on every use/lease/reset. Idempotent.
# Prints "pth" when the editable install had to be repointed and "converted" when the bench was converted.
#   bench-app.sh <link>
set -euo pipefail

link="${1:?usage: bench-app.sh <link>}"
data_dir="$(dirname "$link")"
cd "$FRAPPE_BENCH_ROOT"

[ -f "$link/beeone_app/hooks.py" ] || { echo "bench-app: $link ($(readlink "$link" || true)) has no beeone_app/hooks.py" >&2; exit 1; }
[ "$(readlink apps/beeone_app 2>/dev/null || true)" = "$link" ] || ln -sfn "$link" apps/beeone_app

site_packages="$(./env/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
convert=""
grep -qx hivefirm sites/apps.txt 2>/dev/null && convert=1
if [ -n "$convert" ] || [ -e "$site_packages/hivefirm.pth" ] || [ -L apps/hivefirm ]; then
  ./env/bin/pip uninstall -q -y hivefirm >/dev/null 2>&1 || true
  rm -f "$site_packages/hivefirm.pth" "$data_dir/hivefirm-current" "$data_dir/hivefirm-use.stamp"
  [ -L apps/hivefirm ] && rm -f apps/hivefirm
fi

if ! compgen -G "$site_packages/beeone_app-*.dist-info" >/dev/null; then
  ./env/bin/pip install -q -e apps/beeone_app >/dev/null
fi
if [ "$(cat "$site_packages/beeone_app.pth" 2>/dev/null || true)" != "$link" ]; then
  echo "$link" > "$site_packages/beeone_app.pth"
  echo pth
fi
# from / with -I: neither the bench dir nor PYTHONPATH may hide what the .pth gives
got="$(cd / && "$FRAPPE_BENCH_ROOT/env/bin/python" -I -c 'import os, beeone_app; print(os.path.dirname(beeone_app.__file__))')"
if [ "$got" != "$link/beeone_app" ]; then
  echo "bench-app: python imports beeone_app from $got, not from $link/beeone_app (check $site_packages/*.pth)" >&2
  exit 1
fi

if [ -n "$convert" ]; then
  cd sites
  for conf in */site_config.json; do
    ../env/bin/python -m beeone_app.rename_site "${conf%/site_config.json}" >/dev/null 2>&1 || echo "site ${conf%/site_config.json}: not converted" >&2
  done
  ../env/bin/python -c "import json, redis; redis.from_url(json.load(open(\"common_site_config.json\"))[\"redis_cache\"]).flushall()" 2>/dev/null || true
  echo converted
fi
