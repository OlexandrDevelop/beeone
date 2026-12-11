# BeeOne Dev Stack & Testing

Тестовий стенд і запуск тестів для розробки BeeOne на базі платформи BeeOne і PostgreSQL 16.

## Склад стенду
- **PostgreSQL 16**: база даних для сайту `hf-test.localhost`.
- **Redis (cache & queue)**: кешування та черги завдань.
- **BeeOne (frappe)**: контейнер на базі образу frappe/bench з ядром `beeone-16` та встановленим у режимі розробки застосунком `beeone_app` (`pip install -e`).
- **Сайт**: `hf-test.localhost`, створений через `bench new-site` і підготовлений встановленням `beeone_app`. Під час встановлення BeeOne задає стандартну мову `uk`, не фіксуючи мову сайту в `beeone_language`.

---

## 0. Постійний стенд `hf_dev` (основний порядок роботи)

Один стенд живе між задачами, як у звичайного розробника. Між задачами змінюється лише код (`use`), контейнери не перестворюються. Мердж не піднімає новий стенд: база очищується (`reset`), потім ідуть тести.

```bash
dev/stack.sh start [<worktree>]        # один раз: створити й підняти hf_dev (ідемпотентно)
dev/stack.sh use [--force] [--restart] <worktree>   # перемкнути код + bench migrate
dev/stack.sh reset [<worktree>]        # (перемкнути код) + bench reinstall (база з нуля) + migrate
dev/stack.sh status                    # чи працює стенд і який worktree активний
dev/test.sh beeone_app/tests/<...>/test_x.py          # тести йдуть на hf_dev
```

Як це працює:
- Контейнер монтує корінь усіх worktree (`HF_WORKTREES_ROOT`, за замовчуванням `/home/dev/.beebox-server/data/worktrees`) за тим самим абсолютним шляхом, що й на хості. Worktree (задачі чи мердж-кандидат) мають лежати під цим коренем, інакше `use` скаже про це й зупиниться. Інший корінь: `HF_WORKTREES_ROOT=/шлях dev/stack.sh start`.
- Застосунок `beeone_app` підключений через симлінк `/home/frappe/data/beeone-current` (на томі bench). `use` атомарно перемикає його на інший worktree, після чого виконує `bench migrate`. Контейнери не чіпаються.
- `use` ідемпотентний: стан коду (шлях, HEAD, незафіксовані зміни) зберігається після успішного migrate, повторний `use` того самого стану нічого не робить. `--force` примусово виконує migrate. `--restart` перезапускає контейнер, щоб web/worker підхопили новий код (для тестів не потрібно: кожен запуск `dev/test.sh` стартує свій процес).
- `use` не видаляє DocType, яких немає в новому коді: `migrate` лише синхронізує наявні. Для чистої бази використовуйте `reset`.
- `reset` робить `bench --site <site> reinstall --yes` (база сайту відтворюється з нуля, дані попередніх прогонів зникають), знову вмикає `allow_tests`/`developer_mode`, виконує `migrate` та `clear-cache`. Нових контейнерів немає.
- Команди `use` і `reset` серіалізуються блокуванням `~/.config/hivefirm/dev.lock`: дві команди підряд не ламають сайт.
- Ім'я стенду можна змінити змінною `HF_STACK` (за замовчуванням `dev`; проєкт `hf_<HF_STACK>`).
- Знести постійний стенд: `dev/stack.sh down dev`.
- `beeone` (ядро) береться з `BEEONE_SRC` під час створення стенду; `use` і `reset` підтягують ядро стенду вперед до гілки `beeone-16` (`HF_BEEONE_BRANCH`) з `BEEONE_REPO`, щоб пул-стенд не тестував BeeOne на старому ядрі.
- Ядро стенду (`apps/frappe`) береться з того самого коміту, що й застосунок: `use` і `reset` роблять `git fetch <worktree> HEAD` у контейнері й беруть дерево `core/` (`git read-tree`). `.git` worktree задачі вказує на `.git` репозиторію BeeOne, тому стенд монтує його лише для читання (`BEEONE_GIT_DIR` в env-файлі, додається сам). Будь-яка помилка тут зупиняє `use`/`reset`, а не лишає стенд на старому ядрі.
- `use`, `lease` і `reset` щоразу перевіряють застосунок (`dev/bench-app.sh`, його ж виконує entrypoint перед migrate): `apps/beeone_app` і `env/.../beeone_app.pth` вказують на посилання `/home/frappe/data/beeone-current`, а не на worktree (`pip install -e` розкриває посилання), і python імпортує `beeone_app` саме звідти; інакше `.pth` переписується й виконується migrate. Bench зі старою назвою застосунку `hivefirm` конвертується.
- `dev/entrypoint.sh` і `dev/bench-app.sh` монтуються в контейнер з копії `~/.config/hivefirm/dev-scripts/<ім'я>` (оновлюється кожним викликом `stack.sh`), а не з worktree, що створив стенд: після видалення того worktree стенд не перезапускався. Запущений контейнер старого зразка (інший `/dev-scripts` або без `BEEONE_GIT_DIR`) перестворюється під час `start`/`use`/`lease`.
- `BEEONE_SRC` і `BEEONE_REPO` з оболонки ігноруються (BeeBox експортує туди worktree задачі): стенд бере їх лише з env-файлу; для нового env-файлу їх задають `HF_BEEONE_SRC`/`HF_BEEONE_REPO`.
- `bench watch` (esbuild --watch, ~1–1,3 ГБ RAM на стек) за замовчуванням вимкнений: рядок `watch: bench watch` потрапляє в Procfile лише при `HF_WATCH=1` (додайте `HF_WATCH=1` в env-файл стенду `~/.config/hivefirm/<ім'я>.env` або в оточення й перестворіть контейнер frappe). Ассети `beeone_app` збираються один раз: `bench build --app beeone_app` на старті контейнера і в `dev/stack.sh use` після migrate (для e2e, яким потрібен desk). Помилка збірки не зупиняє стенд, але видна попередженням `WARNING: bench build ... failed` у stderr/логу. Без watch правки JS/CSS у вже активному коді підхоплює лише повторний `use --force` (або `bench build`).
- Тести (`BeeOneTestCase`, хук `before_tests`) заповнюють порожні обовʼязкові константи BeeOne Settings (`beeone_app/tests/bootstrap.py`): після `reset` вони порожні.

### Порядок для задачі
```bash
dev/stack.sh use /шлях/до/T-<id>.beeone_app
dev/test.sh beeone_app/tests/<...>/test_x.py
```

### Порядок для мерджу
```bash
dev/stack.sh reset <мердж-кандидат>
for t in $(git diff --name-only main...HEAD | grep -E '^beeone_app/tests/.*test_[^/]*\.py$'); do dev/test.sh $t; done
```

`dev/test.sh` вибирає контейнер так: `HF_STACK` → `STACK_NAME`, якщо такий стенд запущений → `hf_dev` → будь-який запущений `hf_*-frappe-1`.

---

## 0a. Пул постійних стеків для паралельних задач (робочий цикл розробника)

Кілька задач працюють одночасно, тому окрім `hf_dev` (його використовує стадія Merge) є пул `hf_pool1…hf_poolN` (`HF_POOL_SIZE`, за замовчуванням 4; порти web 17101+, socketio 17201+, не перетинаються з `hf_dev`, стеками на задачу й живим сайтом). Стеки пулу живуть між задачами: нова задача лише бере стек в оренду, перемикає код і виконує migrate (хвилини, а не 6–9 хв повного старту).

```bash
dev/stack.sh lease "$PWD"              # взяти вільний стек пулу (або вже орендований цим worktree), перемкнути код, надрукувати ім'я
dev/test.sh beeone_app/tests/<...>/test_x.py   # без HF_STACK тести йдуть на орендованому стеку
dev/stack.sh release "$PWD"            # перед передачею: зняти оренду (стек НЕ зупиняється)
dev/stack.sh pool                      # хто який стек орендує
```

- Оренда атомарна (`flock` на `~/.config/hivefirm/pool.lock`, записи в `~/.config/hivefirm/pool/poolN.lease`: шлях worktree + мітка власника). Повторний `lease` з того самого worktree повертає той самий стек. Оренда вважається вільною, якщо запису нема або worktree-шлях більше не існує (мертвий worktree).
- Якщо `use` (migrate) падає, `lease` сам робить `reset` цього стека. Якщо вільних стеків нема, `lease` не падає одразу: спершу звільняє застарілі оренди, потім чекає (поза `pool_lock`, щоб не блокувати `release`), опитуючи раз на `HF_POOL_POLL` секунд (15), до `HF_POOL_WAIT` секунд (1800), і бере перший звільнений стек. Помилка `all N pool stacks are leased` лише після тайм-ауту.
- Застаріла оренда: worktree не існує, АБО (файл оренди не змінювався понад `HF_POOL_STALE_MIN` хвилин (10) і в worktree нічого не працює: немає процесу з cwd у ньому або з його шляхом у командному рядку — агент, `dev/test.sh`, `reset` стадії злиття, e2e — і немає інших контейнерів із mount цього worktree). Кожне автозвільнення пишеться в лог: `>> released stale lease hf_poolN (t<id>, <причина>)`. `dev/stack.sh pool` показує `active` або `STALE: <причина>`.
- `dev/stack.sh down t<id>` без оренди, env-файлу, контейнерів і томів `hf_t<id>` пише `>> nothing to stop for hf_t<id>` і завершується з кодом 0.
- Виклик BeeBox `dev/stack.sh start "$PWD"` з `STACK_NAME=t<id>` (без `HF_STACK`) стек НЕ орендує: BeeBox викликає його для кожної задачі в черзі, і попередня оренда займала б стеки задач, чиї агенти ще не стартували. Без оренди `start` одразу виходить з кодом 0 (`>> no pool stack leased yet for <wt>; it is leased on first use (dev/test.sh, reset, e2e)`); якщо оренда вже є, перевіряє/піднімає свій стек. Ліниво стек орендують `dev/test.sh` (потім `use` цього стека; ніколи не `hf_dev`), `dev/stack.sh reset <wt>` (без оренди бере вільний стек і скидає його) та `dev/e2e/run.sh` (`lease`/`release`). `dev/stack.sh down t<id>` для оренди = `release`, стеки пулу не знищуються. Старі стеки `hf_t<id>` (створені з явним `HF_STACK`/`up`) знищуються, як раніше.
- `HF_STACK=<ім'я>` лишається явним перевизначенням для `stack.sh` і `test.sh`.
- `start`, `use`, `reset` і `up` перед `wait_for_web` гарантують `default_site` у `sites/common_site_config.json` (`bench use`, за потреби з перезапуском frappe). Без нього після обірваного першого install ping без Host дає `404 … does not exist`. `wait_for_web` при такій відповіді один раз виправляє `default_site`, а якщо не допомогло, зупиняється з поясненням, а не чекає 10 хв.

---

## 1. Стенд на задачу (старий порядок, лишається робочим)

Кожна задача може піднімати свій ізольований стенд:
```bash
dev/stack.sh up <ім'я_задачі>
```
Наприклад:
```bash
dev/stack.sh up fnd002
```
Скрипт:
- створює конфігураційний файл `~/.config/hivefirm/<ім'я>.env` (за зразком `dev/stack.env.example`) з безпечними випадковими паролями;
- перевіряє наявність спільних кешів (`ensure-caches.sh`);
- запускає docker compose проєкт `hf_<ім'я>`;
- очікує готовності веб-сервера `hf-test.localhost`.

Під час першого запуску `dev/entrypoint.sh` ініціалізує bench, встановлює BeeOne у режимі editable, створює сайт через `bench new-site`, встановлює на ньому застосунок `beeone_app`, вмикає `allow_tests` і `developer_mode`, задає адресу сайту та виконує міграції. Початкова мова `uk` задається хуком встановлення BeeOne.

Щоб переглянути конфігурацію запущеного стенду:
```bash
dev/stack.sh env <ім'я_задачі>
```

---

## 2. Як запустити тести задачі

Для запуску тестів конкретної задачі використовуйте `dev/test.sh`. Можна передавати як шлях до файлу, так і модуль:
```bash
dev/test.sh beeone_app/tests/core/test_fnd_002_stack.py
```
або
```bash
dev/test.sh beeone_app.tests.core.test_fnd_002_stack
```

Властивості запуску тестів:
- Запускає тести через ядро тестування платформи для сайту `hf-test.localhost`.
- Вимірює та виводить час виконання кожного тесту.
- Якщо бодай один тест триває понад 20 секунд (повільний тест), запуск завершується з ненульовим кодом помилки.

---

## 3. Як запустити всі тести

Для запуску всіх наявних тестів застосунку (`beeone_app/tests/**/test_*.py`):
```bash
dev/test-all.sh
```
Скрипт по черзі проганяє кожен тестовий файл через `dev/test.sh` і наприкінці виводить підсумок:
- кількість успішних (пройшло)
- кількість помилок (впало)
- кількість повільних тестів (повільні)

---

## 4. Як прибрати стенд (stack down)

Після завершення роботи або тестування стенд видаляється разом з усіма томами та конфігурацією задачі:
```bash
dev/stack.sh down <ім'я_задачі>
```
Наприклад:
```bash
dev/stack.sh down fnd002
```
Це зупиняє контейнери та видаляє томи бази даних і сайту, запобігаючи накопиченню сміття на хост-системі.

- `start` не чіпає стек, що вже працює: `dc up -d` викликається лише коли контейнер зупинено або його немає, тож контейнери не перестворюються (`StartedAt` не змінюється) і команда завершується за секунди.
- Якщо worktree, на який вказує активне посилання `beeone-current`, видалено (BeeBox прибирає worktree після Done), `start` і `use` самі перемикають посилання на переданий worktree ДО очікування web. Ручні `ln -sfn` і `docker restart` не потрібні. Те саме робить entrypoint, коли `HF_INITIAL_SRC` ще існує.
