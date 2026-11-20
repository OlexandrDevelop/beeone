#!/bin/bash
# Браузерні тести HiveFirm (Playwright, Chromium у Docker).
#   dev/e2e/run.sh test [ID…] [-- аргументи playwright]  сценарії dev/e2e/scenarios (фільтр за ID: UI-001 PRD-01)
#   dev/e2e/run.sh prepare                               підготовка сайту: тестовий користувач і довідники
#   dev/e2e/run.sh [crawl]                               обхід меню (crawl.cjs)
#   dev/e2e/run.sh update-baselines                      оновити еталонні скриншоти NF-01 (dev/e2e/baselines)
#   dev/e2e/run.sh defects [--check]                     зведена таблиця реєстру дефектів docs/тестування/дефекти
# Сайт: пул-стек, лізнутий цим worktree (dev/stack.sh lease "$PWD"), або E2E_URL E2E_USER E2E_PASSWORD
# (і E2E_ADMIN_PASSWORD для prepare; E2E_NETWORK — мережа контейнера браузера, типово host;
# E2E_HIVEFIRM_SHA, E2E_BEEONE_SHA — знімок, коли сайт не пул-стек) вручну.
# Живий сайт користувача для тестів не використовувати.
# Необов'язково: OUT=/tmp/hf-e2e (звіти, скриншоти, trace); для crawl — ONLY=sales,money, SETTLE_MS=2500.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd -P)
IMAGE=mcr.microsoft.com/playwright:v1.57.0-noble
CACHE=${E2E_CACHE:-$HOME/.cache/hivefirm-e2e}
OUT=${OUT:-/tmp/hf-e2e}
CMD=${1:-crawl}
[ $# -gt 0 ] && shift

# реєстр дефектів не потребує сайту: node хоста або образу Playwright
if [ "$CMD" = defects ]; then
	if command -v node >/dev/null; then exec node "$HERE/defects.cjs" "$REPO" "$@"; fi
	exec docker run --rm -v "$REPO:/repo:ro" "$IMAGE" node /repo/dev/e2e/defects.cjs /repo "$@"
fi

# адреса й адміністратор лізнутого пул-стеку; тестовий користувач — той, кого створює prepare.js
from_lease() {
	local dir=${HF_POOL_DIR:-$HOME/.config/hivefirm/pool} f stack="" env
	for f in "$dir"/*.lease; do
		[ -f "$f" ] && [ "$(sed -n 1p "$f")" = "$REPO" ] && stack=$(basename "$f" .lease)
	done
	[ -n "$stack" ] || { echo "Немає пул-стеку для $REPO: dev/stack.sh lease \"\$PWD\" або задайте E2E_URL, E2E_USER, E2E_PASSWORD" >&2; exit 1; }
	env=$HOME/.config/hivefirm/$stack.env
	# браузер працює в мережі контейнера frappe і відкриває сайт за адресою host_name стеку (localhost:WEB_PORT);
	# lib/port-proxy.js пересилає її на порт сайту 8000, тож сервер теж досягає цієї адреси (PDF друку — wkhtmltopdf)
	PORT=$(grep '^WEB_PORT=' "$env" | cut -d= -f2)
	E2E_NETWORK="container:hf_$stack-frappe-1"
	export E2E_URL="http://localhost:$PORT"
	export E2E_ADMIN_PASSWORD=${E2E_ADMIN_PASSWORD:-$(grep '^ADMIN_PASSWORD=' "$env" | cut -d= -f2)}
	export E2E_USER=${E2E_USER:-e2e@hivefirm.test} E2E_PASSWORD=${E2E_PASSWORD:-E2e-Test-Pass-1}
	# знімок прогону: HiveFirm — код worktree, лізнутого стеком; beeone — apps/frappe у контейнері стеку
	E2E_HIVEFIRM_SHA=${E2E_HIVEFIRM_SHA:-$(sha_of git -C "$REPO")}
	E2E_BEEONE_SHA=${E2E_BEEONE_SHA:-$(sha_of docker exec -w /tmp "hf_$stack-frappe-1" git -C /home/frappe/data/frappe-bench/apps/frappe)}
	export E2E_HIVEFIRM_SHA E2E_BEEONE_SHA
	echo ">> пул-стек hf_$stack: $E2E_URL, HiveFirm $E2E_HIVEFIRM_SHA, beeone $E2E_BEEONE_SHA" >&2
}

# SHA коміту репозиторію (команда git з аргументами до репозиторію); «+змінено», якщо є незакомічені зміни
sha_of() {
	local sha
	sha=$("$@" rev-parse HEAD 2>/dev/null) || { echo "невідомо"; return; }
	[ -n "$("$@" status --porcelain --untracked-files=no 2>/dev/null)" ] && sha="$sha+змінено"
	echo "$sha"
}
LEASED="" PORT=""
E2E_NETWORK=${E2E_NETWORK:-host}
if [ -z "${E2E_URL:-}" ]; then from_lease; LEASED=1; fi
: "${E2E_URL:?}" "${E2E_USER:?}" "${E2E_PASSWORD:?}"
mkdir -p "$CACHE" "$OUT" "$HERE/baselines"

# playwright-core для crawl.cjs і @playwright/test для сценаріїв, раз у кеші (паралельні задачі — під замком)
install() {
	local dir=$1 pkg=$2
	[ -d "$dir/node_modules/$pkg" ] && return
	mkdir -p "$dir"
	flock "$CACHE/.install.lock" docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$dir:/pw" "$IMAGE" \
		bash -c "cd /pw && [ -d node_modules/$pkg ] || { npm init -y >/dev/null && npm i $pkg@1.57.0 >/dev/null; }"
}

# node у образі Playwright; на пул-стеку спершу запускається пересилання порту (див. from_lease)
node_run() {
	local proxy=""
	[ -n "$PORT" ] && proxy="node /e2e/lib/port-proxy.js $PORT 8000 & sleep 0.3;"
	docker run --rm --network "$E2E_NETWORK" --ipc host -u "$(id -u):$(id -g)" -e HOME=/tmp \
		-e E2E_URL -e E2E_USER -e E2E_PASSWORD -e E2E_ADMIN_PASSWORD -e E2E_HIVEFIRM_SHA -e E2E_BEEONE_SHA -e E2E_NF_ORDERS -e E2E_NF_POSTED -e OUT=/out -e CI=1 -e NODE_PATH=/pw/test/node_modules \
		-v "$HERE:/e2e:ro" -v "$HERE/baselines:/e2e/baselines" -v "$CACHE:/pw:ro" -v "$OUT:/out" -w /e2e "$IMAGE" bash -c "$proxy exec \"\$@\"" node_run "$@"
}

prepare() {
	: "${E2E_ADMIN_PASSWORD:?пароль Administrator потрібен для підготовки сайту}"
	node_run node /e2e/prepare.js
}

case "$CMD" in
	crawl | *.cjs)
		[ -d "$CACHE/node_modules/playwright-core" ] || docker run --rm -v "$CACHE:/pw" "$IMAGE" bash -c 'cd /pw && npm init -y >/dev/null && npm i playwright-core@1.57.0 >/dev/null'
		if [ -n "$LEASED" ]; then
			prepare
			node_run env ONLY="${ONLY:-}" SETTLE_MS="${SETTLE_MS:-}" FREEZE_MS="${FREEZE_MS:-}" PW_CORE=/pw/node_modules/playwright-core node "/e2e/${CMD%.cjs}.cjs"
			exit $?
		fi
		exec docker run --rm --network host --ipc host \
			-e E2E_URL -e E2E_USER -e E2E_PASSWORD -e ONLY -e SETTLE_MS -e FREEZE_MS -e OUT=/out -e PW_CORE=/pw/node_modules/playwright-core \
			-v "$HERE:/e2e:ro" -v "$CACHE:/pw:ro" -v "$OUT:/out" "$IMAGE" node "/e2e/${CMD%.cjs}.cjs"
		;;
	prepare)
		prepare
		;;
	test)
		ids=() extra=()
		while [ $# -gt 0 ]; do
			if [ "$1" = "--" ]; then shift; extra=("$@"); break; fi
			ids+=("$1"); shift
		done
		install "$CACHE/test" @playwright/test
		[ -n "${E2E_ADMIN_PASSWORD:-}" ] && prepare
		grep_args=()
		# ID — ціле слово: UI-01 не вибирає UI-010
		[ ${#ids[@]} -gt 0 ] && grep_args=(--grep "\\b($(IFS='|'; echo "${ids[*]}"))\\b")
		rm -rf "$OUT/results" "$OUT/report" "$OUT/junit.xml" "$OUT/results.json" "$OUT/snapshot.json"
		rc=0
		node_run node /pw/test/node_modules/@playwright/test/cli.js test -c /e2e/playwright.config.js "${grep_args[@]}" "${extra[@]}" || rc=$?
		echo ">> звіт: $OUT/report/index.html, знімок (SHA, BUG-id): $OUT/snapshot.json, JUnit: $OUT/junit.xml, скриншоти й trace: $OUT/results" >&2
		exit $rc
		;;
	update-baselines)
		# еталони NF-01 перезаписуються поточним виглядом; зміни PNG — у git diff
		exec "$0" test NF-01 -- --update-snapshots
		;;
	*)
		echo "Використання: $0 test [ID…] [-- аргументи] | prepare | crawl | update-baselines | defects [--check]" >&2
		exit 2
		;;
esac
