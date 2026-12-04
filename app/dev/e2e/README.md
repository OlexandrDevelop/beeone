# Браузерні тести HiveFirm (e2e)

Виконувані сценарії з переліку [docs/тестування/сценарії-e2e.md](../../docs/тестування/сценарії-e2e.md):
`@playwright/test` (Node) і Chromium в образі `mcr.microsoft.com/playwright:v1.57.0-noble`; пакети кешуються в
`~/.cache/beeone-e2e` (`node_modules/playwright-core` — для `crawl.cjs`, `test/node_modules/@playwright/test` — для сценаріїв).
На хості потрібен лише Docker.

## Запуск

```bash
dev/stack.sh lease "$PWD"          # пул-стек цього worktree (hf_poolN, сайт на 127.0.0.1:1710N)
dev/e2e/run.sh test                # усі сценарії
dev/e2e/run.sh test UI-001 UI-005  # лише ці ID (ID — ціле слово: UI-01 не вибирає UI-010)
dev/e2e/run.sh test -- --list      # після «--» — аргументи playwright test
dev/e2e/run.sh prepare             # лише підготовка сайту
dev/e2e/run.sh                     # обхід меню crawl.cjs (як раніше; з E2E_URL… або на пул-стеку)
dev/e2e/run.sh defects             # реєстр дефектів (див. «Дефекти»)
dev/e2e/run.sh update-baselines    # оновити еталонні скриншоти NF-01 (dev/e2e/baselines, зміни PNG — у git diff)
dev/stack.sh release "$PWD"        # перед передачею задачі
```

`run.sh test` бере адресу сайту й пароль адміністратора з пул-стеку, лізнутого цим worktree
(`~/.config/hivefirm/pool/*.lease` → `~/.config/hivefirm/poolN.env`), запускає `prepare.js`, потім сценарії.
Інший сайт: `E2E_URL`, `E2E_USER`, `E2E_PASSWORD` (і `E2E_ADMIN_PASSWORD` для підготовки) вручну.
Живий сайт користувача для тестів не використовувати.

На пул-стеку браузер працює в мережі контейнера frappe (`--network container:hf_poolN-frappe-1`) і відкриває сайт за
`host_name` стеку `http://localhost:<WEB_PORT>`; `lib/port-proxy.js` пересилає цю адресу на порт сайту 8000. Так сервер
досягає тієї самої адреси, що й браузер (PDF друку: wkhtmltopdf завантажує сторінку за `host_name`).

Результати — в `OUT` (типово `/tmp/hf-e2e`):

| Що | Де |
|---|---|
| HTML-звіт (кроки, вкладення, trace) | `OUT/report/index.html` |
| JUnit / JSON | `OUT/junit.xml`, `OUT/results.json` |
| знімок: SHA HiveFirm і beeone, BUG-id і їхній результат | `OUT/snapshot.json` (SHA — і в заголовку HTML-звіту) |
| скриншот тесту з позначкою BUG | `OUT/results/<тест>/bug-screenshot.png` |
| скриншот, trace і `error-context.md` упалого тесту | `OUT/results/<тест>/` |

Trace: `docker run --rm -v OUT:/out -p 9323:9323 mcr.microsoft.com/playwright:v1.57.0-noble npx playwright show-trace /out/results/<тест>/trace.zip`
або <https://trace.playwright.dev>.

## Підготовка сайту (`prepare.js`)

Ідемпотентна, запускається перед кожним прогоном: завершує майстер налаштування; заповнює порожні константи обліку
(валюта обліку UAH, основна організація, ставка ПДВ, стани нових замовлень, статті руху грошей, напрям діяльності);
створює тестового користувача `e2e@beeone_app.test` (усі ролі з доступом до робочого столу, крім ролей, що знімають
контролі: `Negative Stock Poster`, `Credit Limit Override`) і довідники «ТОВ E2E Тест», «Склад E2E», «Підрозділ E2E»,
«Каса E2E», банк 300001 і «Поточний рахунок E2E», облікову політику з 01.01.2026. Назви — у `lib/data.js` (`DATA`).

Увага: пропуск `Negative Stock Poster` не діє повністю — користувач e2e має роль «Керівник», а `grant_head_posting_roles`
(`beeone_app/sales/platform.py`) додає цю роль кожному «Керівнику» за задумом
(docs/продажі/видаткова-накладна.md:652). Тож e2e-користувач **може** проводити відвантаження в мінус. Сценарії, що
перевіряють контроль від'ємного залишку, беруть користувача без «Керівник» через `S.user_with_roles` (`lib/sales.js`),
напр. лише «Менеджер з продажу» (так робить PRD-06).

## Структура

```
dev/e2e/
  run.sh                 запуск: test | prepare | crawl
  playwright.config.js   один воркер, таймаут 3 хв, звіти html/junit/json + знімок SHA, скриншот і trace упалих
  defects.cjs            зведена таблиця реєстру дефектів (run.sh defects)
  prepare.js             підготовка сайту
  crawl.cjs              обхід меню (UI-003/UI-008/UI-014 для всіх сторінок; окремий інструмент)
  lib/fixtures.js        test, expect: фікстури api, admin, desk, page (увійшов), js_errors (UI-014), tag
  lib/desk.js            дії в оболонці: меню, вікна, форма, таблична частина, проведення, звіт, англійські слова
  lib/snapshot-reporter.js  OUT/snapshot.json: SHA HiveFirm і beeone, BUG-id прогону
  lib/api.js             REST-клієнт /api/resource, /api/method; make_tag()
  lib/data.js            DATA, refs(), make_counterparty/…/make_customer_order — тестові дані через API
  lib/sales.js           розділ 4 «Продажі»: документи продажу через API, рухи й залишки регістрів, команди форми
                         («Створити на підставі», «Провести» з відмовою сервера, друк: `open_print` — підменю «Друк» → форма → перегляд друку), звіт з відборами
  scenarios/<розділ>.spec.js   сценарії розділу (ui.spec.js — розділ 0 «Оболонка й загальне», kom.spec.js — розділ 1 «Компанія і налаштування», knt.spec.js — розділ 2 «Контрагенти», prd.spec.js — розділ 4 «Продажі»)
```

Фікстури кожного сценарію: сторінка вже увійшла під тестовим користувачем; розкладка вікон користувача скинута
(`frappe.beeone.shell.reset_layout`); після сценарію — перевірка, що в консолі браузера немає JS-помилок і помилок сервера
(UI-014; шум мережі ігнорується). Сценарій без входу: `test.use({ logged_in: false })`; очікувана помилка консолі:
`test.use({ ignore_console: [/…/] })`.

Основні дії `desk` (див. коментарі в `lib/desk.js`):

| Що | Методи |
|---|---|
| вхід, вихід, робочий стіл | `login_form`, `logout`, `open`, `shell_ready`, `idle`, `sections` |
| меню розділів | `open_section(id)`, `run_command(label)`, `menu(id, label)` |
| вікна і панель задач | `windows`, `active`, `window(key)`, `task_button(key)`, `window_button(win, "min"/"max"/"close")`, `drag_point`, `close_all` |
| список | `open_list(doctype)` (без збережених відборів), `list_filter`, `list_filter_link`, `list_rows`, `forget_list_filters` |
| форма | `open_form`, `new_doc`, `new_form` (кнопкою списку), `field`, `input`, `fill`, `fill_link`, `select`, `select_tab`, `value`, `doc`, `save`, `save_and_close`, `post` (проведення) |
| таблична частина | `rows`, `row`, `cell`, `fill_cell` (у комірці), `add_row`, `row_command`, `table_command`, `row_value` |
| звіт | `open_report(name, filters)`, `report_rows()` |
| тексти | `english_words(selector)` — неперекладені слова (правила `crawl.cjs`) |
| форма: запис із відмовою (розділи 1, 2) | `try_write` — кнопка «Записати»; `{ ok, text }` — відповідь сервера (повідомлення й виняток) або повідомлення на екрані, якщо форма не записала сама |
| документи (розділи 5, 6) | `write` (кнопка «Записати»), `show_field` (поле на будь-якій вкладці), `create_on_basis(label, doctype)` («Створити на підставі»), `report(name, filters)` (звіт з відборами, оновлений) |
| обхід дефекту форми | `change(field, idx, check)` — чекає «При зміні» форми; якщо форма його не виконала — виконує обробник сервера (`field_changed`) і пише поле в `desk.missed` для `expect.soft(desk.missed, "BUG …")`; `basis_rows()` — рядки й шапка підстави в модель форми; `model_row`, `model_set`, `drop_empty_rows` |

Обхід дефекту потрібен, щоб сценарій після перевірки дефекту (`expect.soft … BUG`) дійшов до решти перевірок (проведення, рухи,
звіти). Без дефекту `change` нічого не виконує замість форми, `desk.missed` порожній, і тест з позначкою BUG повідомляє
«expected to fail, but passed».

Дані розділів 1, 2 (`lib/data.js`): `rnokpp(seed)` (правильний РНОКПП), `drop_organization(admin, name)` (організація тесту без документів із касою, політиками й відповідальними). Сценарій, що змінює налаштування обліку (`BeeOne Settings`), повертає їх у `finally`; опцію «кілька організацій» вмикає лише на сайті з однією організацією (її не вимкнути, коли організацій більше).

Дані розділів 5, 6 (`lib/data.js`): `make_supplier` (постачальник із договором «З постачальником»), `make_warehouse`,
`make_organization(admin, tag, cost_method)`, `goods_row`, `post_purchase_receipt`, `post_sales_shipment`, `moves(api, register, registrar)`
(рухи документа), `balance(api, register, filters)` (залишок — сума ресурсу: видаток пишеться від'ємним, docs/05-платформа.md).
Сценарій, що вмикає опцію обліку (ордерна схема, комірки), наприкінці скасовує проведення своїх документів і вимикає опцію.

## Розділ 15 «Адміністрування і права» і «Нефункціональні» (`adm.spec.js`, `nf.spec.js`, `lib/adm.js`)

- `lib/adm.js`: `make_user`, `login_as` (браузер від імені іншого користувача), `roles_of`, `attempt` (відмова як дані), `upload_csv`, `ensure_volume`, `pool`, `contrast_report` (контраст тексту й світлі плями).
- ADM-01 працює з власними профілями, групами й користувачами з tag; там, де група не видала права (синхронізації немає), ролі виставляються напряму, щоб перевірити саме права.
- NF-01: еталони — `dev/e2e/baselines/*.png` (маска на даті, часі, рядках списку, допуск 2 %); оновлення — `run.sh update-baselines`.
- NF-02: обсяг сценарій створює сам і лишає на сайті (наступні запуски доповнюють): `E2E_NF_ORDERS` (типово 3000 чернеток замовлень; 19 000 з doc — понад 15 хв), `E2E_NF_POSTED` (типово 150 проведених надходжень для звітів). Пороги з doc: список і форма — 2 с, звіт за рік — 5 с (медіана з 3 вимірів).
- NF-03: тема «Dark» вмикається користувачу e2e і повертається в `finally`.

## Новий сценарій

```js
// scenarios/prd.spec.js — розділ 4 «Продажі»
const { test, expect } = require("../lib/fixtures");
const { refs, make_customer_order } = require("../lib/data");

test("PRD-01 Замовлення покупця: ціни, ПДВ, суми, проведення, стан «В роботі», резерв", async ({ page, desk, api, tag }) => {
	const { order } = await make_customer_order(api, tag, { qty: 2, price: 100 }); // дані — через API, з унікальним tag
	await desk.open();
	await desk.open_form("Customer Order", order.name);
	await desk.select_tab("Товари, послуги");
	await desk.fill_cell("inventory", 1, "qty", 3);
	await desk.post();
	// очікування — з doc сценаріїв і docs/<підсистема>, не з поведінки програми
	expect((await api.get_doc("Customer Order", order.name)).docstatus).toBe(1);
});
```

## Правила

- Кореневий `.gitignore` ігнорує каталоги `lib/`: новий файл у `dev/e2e/lib` додається `git add -f` (наявні вже відстежуються).

- Один тест = один ID з doc; назва тесту починається з ID (`"PRD-01 …"`), файли — `scenarios/<розділ>.spec.js`.
- Очікування беруться з `docs/тестування/сценарії-e2e.md` і `docs/<підсистема>`, не з поведінки програми.
- Дані сценарію створюються через API з унікальним `tag` (`E2E-…`) — сценарії незалежні й повторювані на тому самому сайті;
  записи з `DATA` (prepare) лише читаються.
- Дефект продукту (а не тесту) код продукту не виправляє: заводиться файл дефекту, а тест позначається
  `test.fail(true, "BUG <id>")` — див. «Дефекти» нижче.
- Unit-тести `beeone_app/tests` не змінюються.

## Дефекти

Реєстр — у репозиторії, з прив'язкою до знімка коміту: один дефект = один файл
`docs/тестування/дефекти/<ID-сценарію>-<n>.md` (наприклад `PRD-03-1.md`; `n` — наступний вільний номер для сценарію,
спільного лічильника немає, тож паралельні задачі не конфліктують). Шаблон — `docs/тестування/дефекти/_шаблон.md`.

Frontmatter: `id`, `scenario`, `title`, `status` (`open` | `fixed` | `wontfix`), `found` (дата ISO), `found_in` (SHA HiveFirm),
`beeone` (SHA beeone на стеку), `fixed_in` (порожньо, поки `open`), `doc` (`docs/…:рядок` — що каже специфікація),
`task` (T-id, коли дефект узято в роботу). Тіло: кроки відтворення, очікувано за docs, фактично, докази зі звіту прогону.

Знімок прогону: `run.sh test` бере SHA HiveFirm (HEAD worktree, лізнутого стеком) і beeone (HEAD `apps/frappe` у
контейнері стеку; `+змінено` — є незакомічені зміни), показує їх у заголовку HTML-звіту і пише в `OUT/snapshot.json`
разом зі списком BUG-id прогону та результатом кожного («відтворено» / «не відтворено — тест пройшов»). Тест із позначкою
BUG зберігає `OUT/results/<тест>/bug-screenshot.png`.

Життєвий цикл:

1. **Знайдено.** Сценарій падає через продукт (а не через тест). Код продукту не виправляється. Завести файл з шаблону:
   `status: open`, `found_in` і `beeone` — із `OUT/snapshot.json` прогону, у якому дефект відтворено (прогін — на
   закомічених змінах, без `+змінено`), `doc` — рядок специфікації. У тесті — `test.fail(true, "BUG <id>")` і коментар
   `// BUG <id>: <коротко> — docs/тестування/дефекти/<id>.md` біля перевірки. Якщо після перевірки дефекту сценарій має
   йти далі — `expect.soft(…)`; кілька дефектів одного тесту — кілька викликів `test.fail(true, "BUG …")`.
2. **У роботі.** Задача, що виправляє дефект, пише свій T-id у `task`.
3. **Виправлено.** Playwright повідомляє «expected to fail, but passed», у знімку — «не відтворено — тест пройшов».
   Тоді: `status: fixed`, `fixed_in: <SHA HiveFirm цього прогону>`, позначку `test.fail(true, "BUG <id>")` прибрати
   (файл лишається як історія). Рішення не виправляти — `status: wontfix` і причина в тілі; позначку теж прибрати.

Зведена таблиця (індекс генерується з файлів, не комітиться):

```bash
dev/e2e/run.sh defects           # відкриті / виправлені / wontfix за розділами + перелік
dev/e2e/run.sh defects --check   # те саме; код 1, якщо файл без потрібних полів, BUG-id без файлу
                                 # або закритий дефект ще позначений test.fail
```

## Особливості оболонки, які враховують помічники

- Відбори списків зберігаються для користувача між сеансами: `open_list` спершу скидає їх (`forget_list_filters`).
- Форма відкривається у вікні без заголовка вікна: перетягують за вільне місце голови форми (`drag_point`), позначка
  незаписаних змін — на кнопці панелі задач (`.bo-task-dirty`).
- `frappe.set_route("Form", dt, "new")` лишає зайве вікно «new»; нову форму відкриває `new_doc` (як кнопка списку).
- Довідник з ієрархією відкривається у вікні `List/<doctype>/Hierarchy`; вибір зі списку в полі — у своєму вікні.
- Таблична частина: команди — панель «Команди таблиці» (`Додати`, `Скопіювати` / F9, `Видалити рядок` — для відмічених рядків).
- `frappe.request.ajax_count` може лишатися більшим за нуль; `idle()` чекає власні запити сторінки до `/api/`.
