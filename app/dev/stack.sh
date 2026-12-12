#!/usr/bin/env bash
# BeeOne dev stacks.
# Per-task stacks (legacy, still supported):
#   dev/stack.sh up <ім'я>    (create and start stack hf_<ім'я>)
#   dev/stack.sh down <ім'я>  (stop stack and remove volumes)
#   dev/stack.sh env [<ім'я>] (print env file contents)
# One persistent stack hf_${HF_STACK:-dev} that lives between tasks:
#   dev/stack.sh start [<worktree>]  (create/start it once; idempotent: a running
#                                    stack is never recreated)
#   dev/stack.sh use [--force] [--restart] <worktree>
#                                    (switch code to <worktree> + bench migrate)
#   dev/stack.sh reset [<worktree>]  (switch code, wipe the site DB, migrate)
# Pool of persistent stacks hf_pool1..hf_poolN (N=HF_POOL_SIZE, default 4) for
# parallel tasks; they live between tasks, only code + migrate is switched:
#   dev/stack.sh lease [<worktree>]   (atomically take a free pool stack or the one
#                                     already leased by this worktree, switch code,
#                                     print the stack name; failed migrate -> reset)
#   dev/stack.sh release [<worktree>] (drop the lease, the stack keeps running)
#   dev/stack.sh pool                 (show the leases)
# "start" with STACK_NAME=t<id> and without HF_STACK only checks a lease that the
# worktree already holds (it never takes one); the lease is taken on first use by
# dev/test.sh, reset and e2e. "down t<id>" of a leased task is a release.
# start/use/reset/status on a leased worktree act on its pool stack; reset
# without a lease takes one first. HF_STACK=<name> is always the explicit legacy mode.

set -euo pipefail

if [ -z "${_SG_DOCKER_ACTIVE:-}" ] && ! docker info >/dev/null 2>&1 && command -v sg >/dev/null 2>&1; then
  export _SG_DOCKER_ACTIVE=1
  exec sg docker -c "$0 $*"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

CMD="${1:-}"
NAME="${2:-}"

case "$CMD" in
  lease|release|pool)
    ARGS=("${@:2}")
    NAME="pool"
    ;;
  start|use|reset|status)
    ARGS=("${@:2}")
    NAME="${HF_STACK:-dev}"
    ;;
  env)
    NAME="${2:-${HF_STACK:-dev}}"
    ;;
  up|down)
    if [ -z "$NAME" ]; then
      echo "Usage: $0 up|down <ім'я>" >&2
      exit 1
    fi
    ;;
  *)
    echo "Usage: $0 up|down|env <ім'я> | start|use|reset|status|lease|release [<worktree>] | pool" >&2
    exit 1
    ;;
esac

CONFIG_DIR="$HOME/.config/hivefirm"
# BeeBox exports BEEONE_SRC/BEEONE_REPO (the task's BeeOne worktree) into agent shells. For a stack they are the core
# checkout of its env file, and a value from the shell would win over the env file in docker compose: they are ignored
# (HF_BEEONE_SRC/HF_BEEONE_REPO set them for a new env file).
unset BEEONE_SRC BEEONE_REPO
POOL_SIZE="${HF_POOL_SIZE:-4}"
POOL_PREFIX="${HF_POOL_PREFIX:-pool}"
POOL_DIR="${HF_POOL_DIR:-$CONFIG_DIR/pool}"
POOL_WAIT="${HF_POOL_WAIT:-1800}"
POOL_POLL="${HF_POOL_POLL:-15}"
POOL_STALE_MIN="${HF_POOL_STALE_MIN:-10}"

# start|use|reset|status without HF_STACK act on the pool stack leased by the
# worktree (as dev/test.sh does), so a task agent never touches hf_dev, which
# the merge stage uses.
case "$CMD" in
  start|use|reset|status)
    if [ -z "${HF_STACK:-}" ]; then
      WT_LEASED=""
      _wt=""
      for _a in "${ARGS[@]}"; do case "$_a" in --*) ;; *) _wt="$_a" ;; esac; done
      _wt="$(cd "${_wt:-$REPO_ROOT}" 2>/dev/null && pwd -P || true)"
      if [ -n "$_wt" ]; then
        for _f in "$POOL_DIR"/*.lease; do
          [ -f "$_f" ] || continue
          if [ "$(sed -n 1p "$_f")" = "$_wt" ]; then NAME="$(basename "$_f" .lease)"; WT_LEASED=1; break; fi
        done
      fi
    fi
    ;;
esac

PROJECT="hf_${NAME}"
ENV_FILE="$CONFIG_DIR/${NAME}.env"
DOCKER_COMPOSE="$SCRIPT_DIR/docker-compose.yml"

log() { echo ">> $*"; }
die() { echo "Error: $*" >&2; exit 1; }

# Copy of dev/entrypoint.sh and dev/bench-app.sh mounted at /dev-scripts: a long-lived stack must not mount them from
# the worktree that created it (pool1 mounted a deleted solo worktree and parked on restart, F-369).
DEV_SCRIPTS="$CONFIG_DIR/dev-scripts/$NAME"

stage_dev_scripts() {
  local f
  mkdir -p "$DEV_SCRIPTS"
  for f in entrypoint.sh bench-app.sh; do
    cmp -s "$SCRIPT_DIR/$f" "$DEV_SCRIPTS/$f" && continue
    cp "$SCRIPT_DIR/$f" "$DEV_SCRIPTS/.$f.new" && mv -f "$DEV_SCRIPTS/.$f.new" "$DEV_SCRIPTS/$f"
  done
}

# .git of the BeeOne repository of this checkout (task worktrees refer to it).
beeone_git_dir() {
  git -C "$REPO_ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || echo /home/dev/projects/BeeOne/.git
}

# The variables of the env file are taken from the env file only: a variable of the same name in the shell (BeeBox
# exports BEEONE_SRC) would override it in docker compose.
dc() {
  local k unset=()
  if [ -f "$ENV_FILE" ]; then
    grep -q '^BEEONE_GIT_DIR=' "$ENV_FILE" || echo "BEEONE_GIT_DIR=$(beeone_git_dir)" >> "$ENV_FILE"
    for k in $(sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p' "$ENV_FILE"); do unset+=(-u "$k"); done
  fi
  stage_dev_scripts
  env "${unset[@]}" HF_DEV_SCRIPTS="$DEV_SCRIPTS" \
    docker compose -p "$PROJECT" --env-file "$ENV_FILE" -f "$DOCKER_COMPOSE" "$@"
}

# Make sure sites/common_site_config.json has "default_site": an interrupted
# first install leaves only serve_default_site, then ping without a Host header
# answers 404 "<ip> does not exist" although the site is fine.
ensure_default_site() {
  local i out
  for i in $(seq 1 60); do
    fexec true >/dev/null 2>&1 && break
    sleep 1
  done
  out=$(bench_sh '[ -d "sites/$SITE_NAME" ] || exit 0
    grep -q "\"default_site\"" sites/common_site_config.json && exit 0
    bench use "$SITE_NAME" >/dev/null && echo FIXED
    # a web server that is already up (install is finished) reads the key at start
    pgrep -f "[b]ench serve" >/dev/null && echo RESTART
    true' 2>/dev/null) || return 0
  case "$out" in
    *FIXED*) log "default_site was missing in common_site_config.json, set it (bench use)" ;;
  esac
  case "$out" in
    *RESTART*) log "restarting frappe so that the web server sees default_site"; dc restart frappe ;;
  esac
  return 0
}

wait_for_web() {
  local port="$1" fixed="" notfound=0 body
  local url="http://127.0.0.1:$port/api/method/ping"
  log "waiting for web server at $url"
  for i in $(seq 1 300); do
    if body=$(curl -sS -w '\n%{http_code}' "$url" 2>/dev/null) && [ "${body##*$'\n'}" = "200" ]; then
      log "web server is ready"
      return 0
    fi
    case "$body" in
      *"does not exist"*)
        if [ -z "$fixed" ]; then
          fixed=1
          ensure_default_site
        elif [ $(( ++notfound )) -ge 5 ]; then
          die "web answers 404 \"does not exist\" for 127.0.0.1:$port: no default_site in sites/common_site_config.json and 'bench use' did not help (check 'bench --site \$SITE_NAME execute frappe.ping')"
        fi
        ;;
    esac
    # Keep compose's exit status separate from any output filtering. With
    # pipefail, grep -q can close the pipe early and make a healthy `ps`
    # command appear to have failed with SIGPIPE.
    local ps_output ps_status container_id inspect_output inspect_status
    if ps_output=$(dc ps --all 2>&1); then
      ps_status=0
    else
      ps_status=$?
    fi
    if [ "$ps_status" -ne 0 ]; then
      log "docker compose ps failed (exit $ps_status): $ps_output"
    else
      if container_id=$(dc ps --all -q frappe 2>&1); then
        ps_status=0
      else
        ps_status=$?
      fi
      if [ "$ps_status" -ne 0 ]; then
        log "docker compose ps could not locate frappe container (exit $ps_status): $container_id"
      elif [ -z "$container_id" ]; then
        log "docker compose ps returned no frappe container"
      else
        if inspect_output=$(docker inspect --format '{{.State.Status}} {{.RestartCount}}' "$container_id" 2>&1); then
          inspect_status=0
        else
          inspect_status=$?
        fi
        if [ "$inspect_status" -ne 0 ]; then
          log "docker inspect failed for frappe container $container_id (exit $inspect_status): $inspect_output"
        else
          read -r container_state restart_count <<< "$inspect_output"
          if [ "$container_state" = "exited" ] || [ "$container_state" = "dead" ]; then
            log "frappe container is $container_state (RestartCount=$restart_count). Recent logs:"
            dc logs --tail 40 frappe || true
            die "frappe container exited or crashed unexpectedly"
          fi
        fi
      fi
    fi
    if [ $(( i % 5 )) -eq 0 ]; then
      log "still waiting for web server... ($(( i * 2 ))s)"
    fi
    sleep 2
  done
  log "Recent logs from frappe container:"
  dc logs --tail 40 frappe || true
  die "$url did not answer in 10 minutes"
}

# Default root mounted into the persistent stack: every task worktree and the
# merge candidate must live under it (override with HF_WORKTREES_ROOT).
DEFAULT_WORKTREES_ROOT="/home/dev/.beebox-server/data/worktrees"
BENCH_VOL=/home/frappe/data
LINK=$BENCH_VOL/beeone-current
STAMP=$BENCH_VOL/beeone-use.stamp

env_get() { grep "^$1=" "$ENV_FILE" | head -n1 | cut -d= -f2-; }

fexec() { dc exec -T frappe "$@"; }

# Run a shell snippet in the bench dir inside the frappe container.
bench_sh() {
  fexec bash -c 'cd "$FRAPPE_BENCH_ROOT" && '"$1"
}

acquire_lock() {
  mkdir -p "$CONFIG_DIR"
  exec 9>"$CONFIG_DIR/${NAME}.lock"
  flock -w 3600 9 || die "could not get the lock of stack $NAME"
}

frappe_running() {
  local id
  id=$(dc ps -q frappe 2>/dev/null || true)
  [ -n "$id" ] && [ "$(docker inspect --format '{{.State.Running}}' "$id" 2>/dev/null)" = "true" ]
}

# A running frappe container made by an older docker-compose.yml: its /dev-scripts is not the staged copy or the
# BeeOne .git is not mounted. Prints the reason and returns 0 if so.
frappe_outdated() {
  local id mounts gd
  id=$(dc ps -q frappe 2>/dev/null || true)
  [ -n "$id" ] || return 1
  mounts="$(docker inspect -f '{{range .Mounts}}{{.Source}}>{{.Destination}} {{end}}' "$id" 2>/dev/null)" || return 1
  gd="$(env_get BEEONE_GIT_DIR)"
  case " $mounts" in *" $DEV_SCRIPTS>/dev-scripts "*) ;; *) echo "/dev-scripts is not $DEV_SCRIPTS"; return 0 ;; esac
  case " $mounts" in *" $gd>$gd "*) ;; *) echo "$gd is not mounted"; return 0 ;; esac
  return 1
}

# Bring the stack up only when it is not running (never recreate a running
# container) and make sure the active code link is usable BEFORE waiting for
# the web server: a link to a deleted worktree parks the entrypoint forever.
# $1 (optional): worktree to link when the current target is gone.
ensure_running() {
  local wt="${1:-}" why
  if ! frappe_running; then
    log "stack $PROJECT is not running, starting it"
    dc up -d
  elif why="$(frappe_outdated)"; then
    case "$NAME" in
      "$POOL_PREFIX"[0-9]*)
        log "recreating frappe of $PROJECT: $why"
        dc up -d frappe
        ;;
      # hf_dev belongs to the merge stage: only a warning, it is recreated on purpose ("dc up -d frappe")
      *) log "warning: frappe of $PROJECT is made by an older docker-compose.yml ($why); recreate it to use the current one" ;;
    esac
  fi
  [ -n "$wt" ] && heal_link "$wt"
  ensure_default_site
  wait_for_web "$(env_get WEB_PORT)"
}

require_stack() {
  [ -f "$ENV_FILE" ] || die "persistent stack $PROJECT does not exist. Run '$0 start' first."
  ensure_running "${1:-}"
}

# Repoint the active link to $1 when its target no longer has the app code.
heal_link() {
  local wt="$1" i
  for i in $(seq 1 30); do
    fexec true >/dev/null 2>&1 && break
    sleep 1
  done
  if ! fexec test -f "$LINK/beeone_app/hooks.py"; then
    log "active code $(fexec readlink "$LINK" 2>/dev/null || echo '(none)') is gone, switching the link to $wt"
    fexec rm -f "$STAMP"
    link_worktree "$wt"
  fi
}

# Absolute worktree path that must be visible inside the container.
# The BeeOne repository root (BeeBox passes its worktree) → its app directory app/ (T-2730): the stack runs the app.
app_dir() {
  local p="${1:-}"
  if [ -n "$p" ] && [ ! -f "$p/beeone_app/hooks.py" ] && [ -f "$p/app/beeone_app/hooks.py" ]; then
    p="$p/app"
  fi
  echo "$p"
}

resolve_worktree() {
  local wt root
  [ -n "${1:-}" ] || die "worktree path required"
  wt="$(cd "$(app_dir "$1")" 2>/dev/null && pwd -P)" || die "worktree $1 does not exist"
  [ -f "$wt/beeone_app/hooks.py" ] || die "$wt is not a BeeOne worktree (no beeone_app/hooks.py)"
  root="$(env_get HF_WORKTREES_ROOT)"
  case "$wt/" in
    "$root"/*) ;;
    *) die "$wt is outside $root, which is mounted in the stack. Recreate the stack with HF_WORKTREES_ROOT set to a parent directory." ;;
  esac
  echo "$wt"
}

# Hash of the code state: path, HEAD, tracked diff and untracked files.
fingerprint() {
  local wt="$1"
  {
    echo "$wt"
    git -C "$wt" rev-parse HEAD 2>/dev/null || true
    git -C "$wt" diff HEAD 2>/dev/null || true
    git -C "$wt" ls-files -o --exclude-standard -z 2>/dev/null | (cd "$wt" && xargs -0 -r sha1sum 2>/dev/null) || true
  } | sha1sum | cut -d' ' -f1
}

# Bring the bench BeeOne (apps/frappe, a clone made by "bench init") up to the
# BeeOne branch HF_BEEONE_BRANCH (default beeone-16) of BEEONE_REPO, mounted at
# the same path: BeeOne main follows that branch, and a stack created weeks ago
# would test it against an old core. Only moves forward (a newer bench commit
# made for a task is kept). Prints "changed" when HEAD moved.
sync_beeone() {
  local repo branch wt="${1:-}"
  # one BeeOne repository (T-2725): the app is <repo>/app, the core is <repo>/core of the same commit — the bench core
  # (apps/frappe) takes the tree core/ of the worktree HEAD (git read-tree: tracked files only, node_modules and the
  # built assets stay). Prints "changed" when the tree of the bench core changed.
  # The fetch goes through the .git of the worktree, i.e. the repository .git (BEEONE_GIT_DIR, mounted read-only);
  # any failure stops use/reset: a silent one left pool1 testing an old core (F-369).
  if [ -n "$wt" ] && [ -f "$wt/../core/frappe/__init__.py" ]; then
    local gd want
    gd="$(env_get BEEONE_GIT_DIR)"
    want="$(git -C "$wt" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
    [ "$want" = "$gd" ] || { echo "the git directory of $wt is $want, the stack mounts BEEONE_GIT_DIR=$gd ($ENV_FILE)" >&2; return 1; }
    fexec test -d "$gd" || { echo "$gd is not mounted in $PROJECT (frappe made by an older docker-compose.yml): recreate it with 'docker compose -p $PROJECT ... up -d frappe'" >&2; return 1; }
    fexec bash -c '
      cd "$FRAPPE_BENCH_ROOT/apps/frappe" || exit 1
      git fetch -q "$1" HEAD || { echo "git fetch $1 HEAD failed in the container" >&2; exit 1; }
      tree=$(git rev-parse -q --verify "FETCH_HEAD:core") || { echo "HEAD of $1 has no core/" >&2; exit 1; }
      [ "$(git write-tree 2>/dev/null || true)" = "$tree" ] && exit 0
      git read-tree -u --reset "$tree" && echo changed
    ' _ "$(cd "$wt/.." && pwd -P)"
    return
  fi
  repo="$(env_get BEEONE_REPO 2>/dev/null || true)"
  repo="${repo:-/home/dev/projects/beeone}"
  branch="${HF_BEEONE_BRANCH:-beeone-16}"
  [ -d "$repo/.git" ] || [ -f "$repo/.git" ] || return 0
  fexec bash -c '
    cd "$FRAPPE_BENCH_ROOT/apps/frappe" || exit 0
    git fetch -q "$1" "$2" 2>/dev/null || exit 0
    old=$(git rev-parse HEAD); new=$(git rev-parse FETCH_HEAD)
    [ "$old" = "$new" ] && exit 0
    git merge-base --is-ancestor "$old" "$new" || exit 0
    git checkout -q -f "$new" && echo changed
  ' _ "$repo" "$branch"
}

# Checked on every use/lease/reset (dev/bench-app.sh, also run by the entrypoint): apps/beeone_app and beeone_app.pth
# point at $LINK, python imports beeone_app from $LINK, and a bench of the app under its old name «hivefirm» (T-2726) is
# converted. Prints "pth" and/or "converted" when it changed something; fails when the import still goes elsewhere.
ensure_app() {
  dc exec -T frappe bash -s -- "$LINK" < "$SCRIPT_DIR/bench-app.sh"
}

# ensure_app + sync_beeone before migrate; prints "force" when the bench changed and migrate must run.
prepare_bench() {
  local wt="$1" out force=""
  out="$(ensure_app)" || die "the app link of $PROJECT is broken (see above)"
  case "$out" in *converted*) log "bench converted from hivefirm to beeone_app" >&2; force=1 ;; esac
  case "$out" in *pth*) log "beeone_app.pth did not point at $LINK, repointed" >&2; force=1 ;; esac
  out="$(sync_beeone "$wt")" || die "could not bring the bench core of $PROJECT to $wt (see above)"
  if [ "$out" = "changed" ]; then
    if [ -f "$wt/../core/frappe/__init__.py" ]; then
      log "BeeOne core set to core/ of $(git -C "$wt" log --oneline -1 | cut -c1-60)" >&2
    else
      log "BeeOne updated to $(fexec git -C /home/frappe/data/frappe-bench/apps/frappe log --oneline -1 | cut -c1-60)" >&2
    fi
    force=1
  fi
  [ -z "$force" ] || echo force
}

link_worktree() {
  local wt="$1"
  fexec bash -c "ln -sfn '$wt' '$LINK.new' && mv -T '$LINK.new' '$LINK'"
}

# Tracked files of $1 that are deleted on disk, one per line (T-2837). The migrate/install of a developer_mode site
# deletes "orphaned" Report/Page files of the worktree; after a failed install that is every page/report.
deleted_tracked() { git -C "$1" ls-files -d 2>/dev/null | sort || true; }

# Run "$@" (a bench step) and give back the tracked files it deleted from worktree $1: restored with git checkout,
# with a warning. Keeps the exit status of the step.
guard_worktree() {
  local wt="$1" before after gone rc=0
  shift
  before="$(deleted_tracked "$wt")"
  "$@" || rc=$?
  after="$(deleted_tracked "$wt")"
  gone="$(comm -13 <(printf '%s\n' "$before") <(printf '%s\n' "$after") | sed '/^$/d')"
  if [ -n "$gone" ]; then
    log "WARNING: the bench deleted $(printf '%s\n' "$gone" | wc -l) tracked file(s) of $wt (orphan cleanup); restoring them with git checkout" >&2
    printf '%s\n' "$gone" | tr '\n' '\0' | xargs -0 git -C "$wt" checkout --
  fi
  return "$rc"
}

# A failed install during "bench reinstall" leaves only frappe on the site, and the next reinstall does not bring the
# app back: install beeone_app when the site lacks it.
ensure_site_app() {
  if ! bench_sh 'bench --site "$SITE_NAME" list-apps 2>/dev/null | grep -qw beeone_app'; then
    log "beeone_app is not installed on the site, installing it"
    bench_sh 'bench --site "$SITE_NAME" install-app beeone_app'
  fi
}

migrate_site() {
  bench_sh 'bench --site "$SITE_NAME" migrate'
}

# The part of reset that touches the site: reinstall, app check, migrate.
reset_site() {
  bench_sh 'bench --site "$SITE_NAME" reinstall --yes --admin-password "$ADMIN_PASSWORD" --db-root-username postgres --db-root-password "$DB_ROOT_PASSWORD"' \
    || log "WARNING: bench reinstall failed (see above), checking that beeone_app is installed" >&2
  ensure_site_app
  bench_sh 'bench --site "$SITE_NAME" set-config allow_tests 1 && bench --site "$SITE_NAME" set-config developer_mode 1'
  log "bench migrate"
  bench_sh 'bench --site "$SITE_NAME" migrate && bench --site "$SITE_NAME" clear-cache'
}

cmd_start() {
  local wt="${ARGS[0]:-$REPO_ROOT}"
  # BeeBox calls "start" with STACK_NAME=t<id> for every queued task, also for
  # those whose agent has not started: never take a pool stack here. The stack
  # is leased on first use (dev/test.sh, reset, e2e); a held lease is checked.
  # An explicit HF_STACK keeps the single-stack behaviour.
  if [ -z "${HF_STACK:-}" ] && [[ "${STACK_NAME:-}" =~ ^t[0-9]+$ ]]; then
    if [ -z "${WT_LEASED:-}" ]; then
      log "no pool stack leased yet for $(cd "$wt" 2>/dev/null && pwd -P || echo "$wt"); it is leased on first use (dev/test.sh, reset, e2e)"
      return 0
    fi
    cmd_lease "$wt" "${STACK_NAME}" >/dev/null
    return 0
  fi
  wt="$(cd "$(app_dir "$wt")" && pwd -P)"
  [ -f "$wt/beeone_app/hooks.py" ] || die "$wt is not a BeeOne worktree"
  log "persistent stack $PROJECT"
  mkdir -p "$CONFIG_DIR"
  if [ ! -f "$ENV_FILE" ]; then
    check_old_volumes
    local root="${HF_WORKTREES_ROOT:-$DEFAULT_WORKTREES_ROOT}"
    case "$wt/" in "$root"/*) ;; *) root="$(dirname "$wt")" ;; esac
    HIVEFIRM_SRC="$root" create_env_file
    {
      echo "HF_PERSISTENT=1"
      echo "HF_WORKTREES_ROOT=$root"
      echo "HF_INITIAL_SRC=$wt"
    } >> "$ENV_FILE"
  fi
  "$SCRIPT_DIR/ensure-caches.sh"
  ensure_running "$wt"
  log "stack $PROJECT is ready"
  [ -n "${ARGS[0]:-}" ] && cmd_use "$wt"
  return 0
}

cmd_use() {
  local force="" restart="" wt=""
  set -- "${ARGS[@]}" "$@"
  while [ $# -gt 0 ]; do
    case "$1" in
      --force) force=1 ;;
      --restart) restart=1 ;;
      *) wt="$1" ;;
    esac
    shift
  done
  wt="$(resolve_worktree "$wt")"
  require_stack "$wt"
  acquire_lock
  local fp t0=$SECONDS
  fp="$(fingerprint "$wt")"
  local prep
  prep="$(prepare_bench "$wt")" || exit 1
  [ -z "$prep" ] || force=1
  if [ -z "$force" ] && [ -z "$restart" ] && [ "$(fexec cat "$STAMP" 2>/dev/null || true)" = "$fp" ]; then
    log "$wt is already active and migrated (${SECONDS}s)"
    return 0
  fi
  fexec rm -f "$STAMP"
  log "switching code to $wt"
  link_worktree "$wt"
  if [ -n "$restart" ]; then
    log "restarting frappe container (entrypoint migrates)"
    dc restart frappe
    wait_for_web "$(env_get WEB_PORT)"
  elif fexec test -f "$BENCH_VOL/.parked" 2>/dev/null; then
    wait_for_web "$(env_get WEB_PORT)"
  else
    log "bench migrate"
    guard_worktree "$wt" migrate_site
    # no "bench watch" in the stack (HF_WATCH): build the assets of the new code once
    log "bench build --app beeone_app"
    bench_sh 'bench build --app beeone_app' || log "WARNING: bench build failed, the assets may be stale (see above)" >&2
  fi
  fexec bash -c "echo '$fp' > '$STAMP'"
  log "now using $wt ($(( SECONDS - t0 ))s)"
}

cmd_reset() {
  local wt=""
  if [ -n "${ARGS[0]:-}" ]; then wt="$(resolve_worktree "${ARGS[0]}")"; fi
  if [ -z "${HF_STACK:-}" ] && [ -z "${WT_LEASED:-}" ]; then
    # no lease: take a free pool stack (never hf_dev) and reset that one
    local s
    s="$(cmd_lease "${wt:-$REPO_ROOT}")" || exit 1
    HF_STACK="$s" exec "$SCRIPT_DIR/stack.sh" reset "${wt:-$REPO_ROOT}"
  fi
  require_stack "$wt"
  acquire_lock
  local t0=$SECONDS
  fexec rm -f "$STAMP"
  if [ -n "$wt" ]; then
    log "switching code to $wt"
    link_worktree "$wt"
  else
    wt="$(fexec readlink "$LINK")"
  fi
  prepare_bench "$wt" >/dev/null || exit 1
  log "wiping the database of the site (bench reinstall)"
  guard_worktree "$wt" reset_site
  fexec bash -c "echo '$(fingerprint "$wt")' > '$STAMP'"
  log "database reset on $wt ($(( SECONDS - t0 ))s)"
}

# ---- pool of persistent stacks ----

pool_lock() {
  mkdir -p "$POOL_DIR"
  exec 8>"$CONFIG_DIR/pool.lock"
  flock -w 600 8 || die "could not get the pool lock"
}

pool_unlock() { exec 8>&-; }

# A lease file holds the worktree path (line 1) and the owner label (line 2).
lease_path() { sed -n 1p "$POOL_DIR/$1.lease" 2>/dev/null || true; }

lease_free() {
  local f="$POOL_DIR/$1.lease" p
  [ -f "$f" ] || return 0
  p="$(lease_path "$1")"
  [ -z "$p" ] || [ ! -d "$p" ]
}

pool_worktree() {
  local wt="${1:-$REPO_ROOT}"
  (cd "$wt" 2>/dev/null && pwd -P) || die "worktree $wt does not exist"
}

# Is the lease of pool stack $1 stale? Prints the reason and returns 0 if so.
# Stale = the worktree is gone, or nothing works in it (no process with the
# worktree as cwd or in its command line - agent, dev/test.sh, reset of the merge
# stage, e2e - and no other container mounting it) and the lease file has not been
# touched for HF_POOL_STALE_MIN minutes.
lease_stale() {
  local f="$POOL_DIR/$1.lease" wt age cwds holders
  [ -f "$f" ] || return 1
  wt="$(sed -n 1p "$f")"
  if [ -z "$wt" ] || [ ! -d "$wt" ]; then echo "worktree is gone"; return 0; fi
  age=$(( ( $(date +%s) - $(stat -c %Y "$f") ) / 60 ))
  [ "$age" -ge "$POOL_STALE_MIN" ] || return 1
  # one fork per check: a loop over /proc would take seconds on a busy host
  # (collected first: grep -q on a pipe would fail the pipeline under pipefail)
  cwds="$(readlink /proc/[0-9]*/cwd 2>/dev/null || true)"
  case "
$cwds
" in *"
$wt
"*|*"
$wt/"*) return 1 ;; esac
  # the bracket keeps the grep itself (and its subshell) from matching its own command line
  holders="$(grep -al -- "[${wt:0:1}]${wt:1}/" /proc/[0-9]*/cmdline 2>/dev/null | grep -v "^/proc/$$/" || true)"
  [ -z "$holders" ] || return 1
  if command -v docker >/dev/null 2>&1; then
    local id
    for id in $(docker ps -q 2>/dev/null); do
      docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}} {{range .Mounts}}{{.Source}} {{end}}' "$id" 2>/dev/null \
        | awk -v s="hf_$1" -v w="$wt" '$1==s{next} {for(i=2;i<=NF;i++) if(index($i,w)==1) f=1} END{exit !f}' && return 1
    done
  fi
  echo "no process in the worktree, idle ${age} min"
  return 0
}

# Remove stale leases (call under pool_lock).
pool_release_stale() {
  local k n why owner
  for k in $(seq 1 "$POOL_SIZE"); do
    n="$POOL_PREFIX$k"
    [ -f "$POOL_DIR/$n.lease" ] || continue
    if why="$(lease_stale "$n")"; then
      owner="$(sed -n 2p "$POOL_DIR/$n.lease")"
      rm -f "$POOL_DIR/$n.lease"
      log "released stale lease hf_$n (${owner:-no owner}, $why)" >&2
    fi
  done
}

# Pick a pool stack for $1 (call under pool_lock); prints its name or nothing.
pool_pick() {
  local wt="$1" k s="" warm=""
  for k in $(seq 1 "$POOL_SIZE"); do
    if [ "$(lease_path "$POOL_PREFIX$k")" = "$wt" ]; then echo "$POOL_PREFIX$k"; return; fi
  done
  # a free stack that already exists is warm: prefer it over creating a new one
  for k in $(seq 1 "$POOL_SIZE"); do
    lease_free "$POOL_PREFIX$k" || continue
    if [ -f "$CONFIG_DIR/$POOL_PREFIX$k.env" ]; then echo "$POOL_PREFIX$k"; return; fi
    [ -n "$warm" ] || warm="$POOL_PREFIX$k"
  done
  echo "$warm"
}

cmd_lease() {
  local wt owner="${2:-}" s="" deadline
  wt="$(pool_worktree "$(app_dir "${1:-${ARGS[0]:-}}")")"
  [ -f "$wt/beeone_app/hooks.py" ] || die "$wt is not a BeeOne worktree"
  deadline=$(( SECONDS + POOL_WAIT ))
  while :; do
    pool_lock
    s="$(pool_pick "$wt")"
    if [ -z "$s" ]; then
      pool_release_stale
      s="$(pool_pick "$wt")"
    fi
    if [ -n "$s" ]; then break; fi
    pool_unlock   # wait outside the lock so that release is not blocked
    [ "$SECONDS" -lt "$deadline" ] || die "all $POOL_SIZE pool stacks are leased (see '$0 pool'; waited ${POOL_WAIT}s); release one or raise HF_POOL_SIZE"
    log "all $POOL_SIZE pool stacks are leased, waiting for a free one (up to $(( deadline - SECONDS ))s)" >&2
    sleep "$POOL_POLL"
  done
  printf '%s\n%s\n' "$wt" "${owner:-${STACK_NAME:-}}" > "$POOL_DIR/$s.lease"
  pool_unlock
  log "leased pool stack hf_$s to $wt" >&2
  local rc=0
  HF_STACK="$s" "$SCRIPT_DIR/stack.sh" start "$wt" >&2 || rc=$?
  if [ "$rc" -ne 0 ]; then
    log "use failed on hf_$s (exit $rc), resetting the stack" >&2
    HF_STACK="$s" "$SCRIPT_DIR/stack.sh" reset "$wt" >&2 || { rm -f "$POOL_DIR/$s.lease"; die "reset of hf_$s failed, lease released"; }
  fi
  echo "$s"
}

# release [<worktree>] drops the lease of that worktree; release --owner <label>
# drops the leases recorded for that label (used by "down t<id>").
cmd_release() {
  local f p found=""
  local by_owner=""
  if [ "${ARGS[0]:-}" = "--owner" ]; then by_owner="${ARGS[1]:-}"; else p="$(pool_worktree "$(app_dir "${ARGS[0]:-}")")"; fi
  pool_lock
  for f in "$POOL_DIR"/*.lease; do
    [ -f "$f" ] || continue
    if [ -n "$by_owner" ]; then
      [ "$(sed -n 2p "$f")" = "$by_owner" ] || continue
    else
      [ "$(sed -n 1p "$f")" = "$p" ] || continue
    fi
    rm -f "$f"; found=1
    log "released pool stack hf_$(basename "$f" .lease) (the stack keeps running)"
  done
  pool_unlock
  [ -n "$found" ] || log "no pool lease for ${by_owner:-$p}"
  return 0
}

cmd_pool() {
  local k p st why
  for k in $(seq 1 "$POOL_SIZE"); do
    p="$(lease_path "$POOL_PREFIX$k")"
    if lease_free "$POOL_PREFIX$k"; then st="free"; else
      st="leased by $p ($(sed -n 2p "$POOL_DIR/$POOL_PREFIX$k.lease"))"
      if why="$(lease_stale "$POOL_PREFIX$k")"; then st="$st STALE: $why"; else st="$st active"; fi
    fi
    [ -f "$CONFIG_DIR/$POOL_PREFIX$k.env" ] && st="$st (exists)" || st="$st (not created)"
    echo "hf_$POOL_PREFIX$k: $st"
  done
}

# Does "down <name>" refer to a pool lease (by owner label)? Then it is a release.
pool_owner_leased() {
  local f
  for f in "$POOL_DIR"/*.lease; do
    [ -f "$f" ] && [ "$(sed -n 2p "$f")" = "$1" ] && return 0
  done
  return 1
}

cmd_status() {
  [ -f "$ENV_FILE" ] || die "persistent stack $PROJECT does not exist"
  frappe_running && echo "running" || echo "stopped"
  fexec readlink "$LINK" || true
}

check_old_volumes() {
  if docker volume ls --quiet | grep -q "^${PROJECT}_"; then
    die "Project $PROJECT has old volumes. Run '$0 down $NAME' first."
  fi
}

create_env_file() {
  log "creating $ENV_FILE with random passwords and task-specific config"
  umask 077
  cp "$SCRIPT_DIR/stack.env.example" "$ENV_FILE"

  # Compute stable port offset from name hash
  local hash_num
  hash_num=$(echo -n "$NAME" | cksum | awk '{print $1}')
  local port_offset=$((hash_num % 1000))
  local web_port=$((18000 + port_offset))
  local socketio_port=$((19000 + port_offset))
  case "$NAME" in
    "$POOL_PREFIX"[0-9]*)
      # fixed ports outside the hash range 18000-19999 of the other stacks
      web_port=$((17100 + ${NAME#"$POOL_PREFIX"}))
      socketio_port=$((17200 + ${NAME#"$POOL_PREFIX"}))
      ;;
  esac

  sed -i "s/^DB_ROOT_PASSWORD=.*/DB_ROOT_PASSWORD=$(openssl rand -hex 12)/" "$ENV_FILE"
  sed -i "s/^ADMIN_PASSWORD=.*/ADMIN_PASSWORD=$(openssl rand -hex 8)/" "$ENV_FILE"
  sed -i "s/^SITE_NAME=.*/SITE_NAME=hf-test.localhost/" "$ENV_FILE"
  sed -i "s/^WEB_PORT=.*/WEB_PORT=${web_port}/" "$ENV_FILE"
  sed -i "s/^SOCKETIO_PORT=.*/SOCKETIO_PORT=${socketio_port}/" "$ENV_FILE"

  sed -i "s|^HIVEFIRM_SRC=.*|HIVEFIRM_SRC=${HIVEFIRM_SRC:-$REPO_ROOT}|" "$ENV_FILE"

  BEEONE_SRC="${HF_BEEONE_SRC:-}"
  BEEONE_REPO="${HF_BEEONE_REPO:-}"
  if [ -z "${BEEONE_SRC:-}" ]; then
    if [ -d "$HOME/projects/beeone" ]; then
      BEEONE_SRC="$HOME/projects/beeone"
    elif [ -d "/home/dev/projects/beeone" ]; then
      BEEONE_SRC="/home/dev/projects/beeone"
    else
      BEEONE_SRC="$HOME/projects/beeone"
    fi
  fi
  sed -i "s|^BEEONE_SRC=.*|BEEONE_SRC=${BEEONE_SRC}|" "$ENV_FILE"

  if [ -z "${BEEONE_REPO:-}" ]; then
    local beeone_common_git
    beeone_common_git="$(git -C "$BEEONE_SRC" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
    if [ -n "$beeone_common_git" ]; then
      BEEONE_REPO="$(dirname "$beeone_common_git")"
    else
      BEEONE_REPO="$BEEONE_SRC"
    fi
  fi
  sed -i "s|^BEEONE_REPO=.*|BEEONE_REPO=${BEEONE_REPO}|" "$ENV_FILE"
  sed -i "s|^BEEONE_GIT_DIR=.*|BEEONE_GIT_DIR=$(beeone_git_dir)|" "$ENV_FILE"
}

cmd_up() {
  log "creating stack for $NAME ($PROJECT)"
  check_old_volumes
  mkdir -p "$CONFIG_DIR"

  [ -f "$ENV_FILE" ] || create_env_file

  "$SCRIPT_DIR/ensure-caches.sh"

  log "docker compose up"
  dc up -d

  local web_port
  web_port=$(grep '^WEB_PORT=' "$ENV_FILE" | cut -d= -f2)
  ensure_default_site
  wait_for_web "$web_port"

  log "stack $PROJECT is ready"
}

cmd_down() {
  if [ ! -f "$ENV_FILE" ] && pool_owner_leased "$NAME"; then
    ARGS=(--owner "$NAME")
    cmd_release
    return 0
  fi
  if [ ! -f "$ENV_FILE" ] \
     && [ -z "$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT" 2>/dev/null)" ] \
     && ! docker volume ls --quiet 2>/dev/null | grep -q "^${PROJECT}_"; then
    log "nothing to stop for $PROJECT"
    return 0
  fi
  log "stopping stack $PROJECT"
  if docker compose -p "$PROJECT" ps 2>/dev/null | grep -q .; then
    if [ -f "$ENV_FILE" ]; then
      dc down -v
    else
      docker compose -p "$PROJECT" -f "$DOCKER_COMPOSE" down -v
    fi
  elif docker volume ls --quiet | grep -q "^${PROJECT}_"; then
    log "removing leftover volumes for $PROJECT"
    docker volume ls --quiet | grep "^${PROJECT}_" | xargs -r docker volume rm -f || true
  else
    log "stack $PROJECT is not running"
  fi

  rm -f "$ENV_FILE"
  log "stack $PROJECT removed"
}

cmd_env() {
  if [ ! -f "$ENV_FILE" ]; then
    die "no env file at $ENV_FILE. Run 'up' first."
  fi
  cat "$ENV_FILE"
}

case "$CMD" in
  up)   cmd_up ;;
  down) cmd_down ;;
  env)  cmd_env ;;
  start) cmd_start ;;
  use)   cmd_use ;;
  reset) cmd_reset ;;
  status) cmd_status ;;
  lease)  cmd_lease "${ARGS[0]:-}" ;;
  release) cmd_release ;;
  pool)   cmd_pool ;;
esac
