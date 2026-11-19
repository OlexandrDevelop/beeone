#!/bin/bash
# Обхід інтерфейсу HiveFirm у браузері (Playwright, Chromium у Docker).
#   E2E_URL=https://… E2E_USER=… E2E_PASSWORD=… dev/e2e/run.sh [crawl]
# Необов'язково: ONLY=sales,money (id розділів), OUT=/tmp/hf-e2e (звіт і скриншоти), SETTLE_MS=2500.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
IMAGE=mcr.microsoft.com/playwright:v1.57.0-noble
CACHE=${E2E_CACHE:-$HOME/.cache/hivefirm-e2e}
OUT=${OUT:-/tmp/hf-e2e}
: "${E2E_URL:?}" "${E2E_USER:?}" "${E2E_PASSWORD:?}"
mkdir -p "$CACHE" "$OUT"
[ -d "$CACHE/node_modules/playwright-core" ] || docker run --rm -v "$CACHE:/pw" "$IMAGE" bash -c 'cd /pw && npm init -y >/dev/null && npm i playwright-core@1.57.0 >/dev/null'
exec docker run --rm --network host --ipc host \
	-e E2E_URL -e E2E_USER -e E2E_PASSWORD -e ONLY -e SETTLE_MS -e FREEZE_MS -e OUT=/out -e PW_CORE=/pw/node_modules/playwright-core \
	-v "$HERE:/e2e:ro" -v "$CACHE:/pw:ro" -v "$OUT:/out" "$IMAGE" node "/e2e/${1:-crawl}.cjs"
