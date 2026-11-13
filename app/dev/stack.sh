#!/usr/bin/env bash
# Start, stop, or show env for a task-specific HiveFirm test stack.
# Usage:
#   dev/stack.sh up <ім'я>    (create and start stack hf_<ім'я>)
#   dev/stack.sh down <ім'я>  (stop stack and remove volumes)
#   dev/stack.sh env <ім'я>   (print env file contents)

set -euo pipefail

if [ -z "${_SG_DOCKER_ACTIVE:-}" ] && ! docker info >/dev/null 2>&1 && command -v sg >/dev/null 2>&1; then
  export _SG_DOCKER_ACTIVE=1
  exec sg docker -c "$0 $*"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

CMD="${1:-}"
NAME="${2:-}"

if [ -z "$CMD" ] || [ -z "$NAME" ]; then
  echo "Usage: $0 up|down|env <ім'я>" >&2
  exit 1
fi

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

check_old_volumes() {
  if docker volume ls --quiet | grep -q "^${PROJECT}_"; then
    die "Project $PROJECT has old volumes. Run '$0 down $NAME' first."
  fi
}

cmd_up() {
  log "creating stack for $NAME ($PROJECT)"
  check_old_volumes
  mkdir -p "$CONFIG_DIR"

  if [ ! -f "$ENV_FILE" ]; then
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

    sed -i "s|^HIVEFIRM_SRC=.*|HIVEFIRM_SRC=${REPO_ROOT}|" "$ENV_FILE"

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
  fi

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
  *)    die "unknown command: $CMD. Use up, down, or env" ;;
esac
