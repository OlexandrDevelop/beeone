#!/usr/bin/env bash
# HiveFirm dev stacks.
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
    echo "Usage: $0 up|down|env <ім'я> | start|use|reset|status [<worktree>]" >&2
    exit 1
    ;;
esac

PROJECT="hf_${NAME}"
CONFIG_DIR="$HOME/.config/hivefirm"
ENV_FILE="$CONFIG_DIR/${NAME}.env"
DOCKER_COMPOSE="$SCRIPT_DIR/docker-compose.yml"

log() { echo ">> $*"; }
die() { echo "Error: $*" >&2; exit 1; }

dc() {
  docker compose -p "$PROJECT" --env-file "$ENV_FILE" -f "$DOCKER_COMPOSE" "$@"
}

wait_for_web() {
  local port="$1"
  local url="http://127.0.0.1:$port/api/method/ping"
  log "waiting for web server at $url"
  for i in $(seq 1 300); do
    if curl -fsS "$url" >/dev/null 2>&1; then
      log "web server is ready"
      return 0
    fi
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
LINK=$BENCH_VOL/hivefirm-current
STAMP=$BENCH_VOL/hivefirm-use.stamp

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

# Bring the stack up only when it is not running (never recreate a running
# container) and make sure the active code link is usable BEFORE waiting for
# the web server: a link to a deleted worktree parks the entrypoint forever.
# $1 (optional): worktree to link when the current target is gone.
ensure_running() {
  local wt="${1:-}"
  if ! frappe_running; then
    log "stack $PROJECT is not running, starting it"
    dc up -d
  fi
  [ -n "$wt" ] && heal_link "$wt"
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
  if ! fexec test -f "$LINK/hivefirm/hooks.py"; then
    log "active code $(fexec readlink "$LINK" 2>/dev/null || echo '(none)') is gone, switching the link to $wt"
    fexec rm -f "$STAMP"
    link_worktree "$wt"
  fi
}

# Absolute worktree path that must be visible inside the container.
resolve_worktree() {
  local wt root
  [ -n "${1:-}" ] || die "worktree path required"
  wt="$(cd "$1" 2>/dev/null && pwd -P)" || die "worktree $1 does not exist"
  [ -f "$wt/hivefirm/hooks.py" ] || die "$wt is not a HiveFirm worktree (no hivefirm/hooks.py)"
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

link_worktree() {
  local wt="$1"
  fexec bash -c "ln -sfn '$wt' '$LINK.new' && mv -T '$LINK.new' '$LINK'"
}

cmd_start() {
  local wt="${ARGS[0]:-$REPO_ROOT}"
  wt="$(cd "$wt" && pwd -P)"
  [ -f "$wt/hivefirm/hooks.py" ] || die "$wt is not a HiveFirm worktree"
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
    bench_sh 'bench --site "$SITE_NAME" migrate'
  fi
  fexec bash -c "echo '$fp' > '$STAMP'"
  log "now using $wt ($(( SECONDS - t0 ))s)"
}

cmd_reset() {
  local wt=""
  if [ -n "${ARGS[0]:-}" ]; then wt="$(resolve_worktree "${ARGS[0]}")"; fi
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
  log "wiping the database of the site (bench reinstall)"
  bench_sh 'bench --site "$SITE_NAME" reinstall --yes --admin-password "$ADMIN_PASSWORD" --db-root-username postgres --db-root-password "$DB_ROOT_PASSWORD"'
  bench_sh 'bench --site "$SITE_NAME" set-config allow_tests 1 && bench --site "$SITE_NAME" set-config developer_mode 1'
  log "bench migrate"
  bench_sh 'bench --site "$SITE_NAME" migrate && bench --site "$SITE_NAME" clear-cache'
  fexec bash -c "echo '$(fingerprint "$wt")' > '$STAMP'"
  log "database reset on $wt ($(( SECONDS - t0 ))s)"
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

  sed -i "s/^DB_ROOT_PASSWORD=.*/DB_ROOT_PASSWORD=$(openssl rand -hex 12)/" "$ENV_FILE"
  sed -i "s/^ADMIN_PASSWORD=.*/ADMIN_PASSWORD=$(openssl rand -hex 8)/" "$ENV_FILE"
  sed -i "s/^SITE_NAME=.*/SITE_NAME=hf-test.localhost/" "$ENV_FILE"
  sed -i "s/^WEB_PORT=.*/WEB_PORT=${web_port}/" "$ENV_FILE"
  sed -i "s/^SOCKETIO_PORT=.*/SOCKETIO_PORT=${socketio_port}/" "$ENV_FILE"

  sed -i "s|^HIVEFIRM_SRC=.*|HIVEFIRM_SRC=${HIVEFIRM_SRC:-$REPO_ROOT}|" "$ENV_FILE"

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
  wait_for_web "$web_port"

  log "stack $PROJECT is ready"
}

cmd_down() {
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
esac
