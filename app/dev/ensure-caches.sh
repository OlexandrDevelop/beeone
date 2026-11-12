#!/usr/bin/env bash
# Create the shared download caches if they are missing. Safe to run again.
# The caches are external volumes: "docker compose down -v" keeps them.
set -euo pipefail
if [ -z "${_SG_DOCKER_ACTIVE:-}" ] && ! docker info >/dev/null 2>&1 && command -v sg >/dev/null 2>&1; then
  export _SG_DOCKER_ACTIVE=1
  exec sg docker -c "$0 $*"
fi
for v in beeone_uv_cache beeone_pip_cache beeone_yarn_cache; do
  docker volume inspect "$v" >/dev/null 2>&1 || docker volume create "$v" >/dev/null
done
