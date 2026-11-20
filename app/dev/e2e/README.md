# Браузерні тести HiveFirm (e2e)

Виконувані сценарії з переліку [docs/тестування/сценарії-e2e.md](../../docs/тестування/сценарії-e2e.md):
`@playwright/test` (Node) і Chromium в образі `mcr.microsoft.com/playwright:v1.57.0-noble`; пакети кешуються в
`~/.cache/hivefirm-e2e` (`node_modules/playwright-core` — для `crawl.cjs`, `test/node_modules/@playwright/test` — для сценаріїв).
На хості потрібен лише Docker.

## Запуск

```bash
dev/stack.sh lease "$PWD"          # пул-стек цього worktree (hf_poolN, сайт на 127.0.0.1:1710N)
dev/e2e/run.sh test                # усі сценарії
dev/e2e/run.sh test UI-001 UI-005  # лише ці ID (ID — ціле слово: UI-01 не вибирає UI-010)
dev/e2e/run.sh test -- --list      # після «--» — аргументи playwright test
dev/e2e/run.sh prepare             # лише підготовка сайту
dev/e2e/run.sh                     # обхід меню crawl.cjs (як раніше; з E2E_URL… або на пул-стеку)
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
| скриншот, trace і `error-context.md` упалого тесту | `OUT/results/<тест>/` |

Trace: `docker run --rm -v OUT:/out -p 9323:9323 mcr.microsoft.com/playwright:v1.57.0-noble npx playwright show-trace /out/results/<тест>/trace.zip`
або <https://trace.playwright.dev>.

## Підготовка сайту (`prepare.js`)

Ідемпотентна, запускається перед кожним прогоном: завершує майстер налаштування; заповнює порожні константи обліку
(валюта обліку UAH, основна організація, ставка ПДВ, стани нових замовлень, статті руху грошей, напрям діяльності);
створює тестового користувача `e2e@hivefirm.test` (усі ролі з доступом до робочого столу, крім ролей, що знімають
контролі: `Negative Stock Poster`, `Credit Limit Override`) і довідники «ТОВ E2E Тест», «Склад E2E», «Підрозділ E2E»,
«Каса E2E», банк 300001 і «Поточний рахунок E2E», облікову політику з 01.01.2026. Назви — у `lib/data.js` (`DATA`).

## Структура

```
dev/e2e/
  run.sh                 запуск: test | prepare | crawl
  playwright.config.js   один воркер, таймаут 3 хв, звіти html/junit/json, скриншот і trace упалих
  prepare.js             підготовка сайту
  crawl.cjs              обхід меню (UI-003/UI-008/UI-014 для всіх сторінок; окремий інструмент)
  lib/fixtures.js        test, expect: фікстури api, admin, desk, page (увійшов), js_errors (UI-014), tag
  lib/desk.js            дії в оболонці: меню, вікна, форма, таблична частина, проведення, звіт, англійські слова
  lib/api.js             REST-клієнт /api/resource, /api/method; make_tag()
  lib/data.js            DATA, refs(), make_counterparty/…/make_customer_order — тестові дані через API
  scenarios/<розділ>.spec.js   сценарії розділу (ui.spec.js — розділ 0 «Оболонка й загальне»)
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
- Дефект продукту (а не тесту) код продукту не виправляє: тест позначається `test.fail()` з коментарем
  `// BUG: <що не так>. doc:<рядок> (<ID>)`; перевірка дефекту — звичайна, а якщо після неї сценарій має йти далі —
  `expect.soft(…)`. Такі дефекти перелічуються в коментарі до задачі. Коли дефект виправлять, тест «неочікувано пройде» —
  тоді `test.fail()` знімають.
- Unit-тести `hivefirm/tests` не змінюються.

## Особливості оболонки, які враховують помічники

- Відбори списків зберігаються для користувача між сеансами: `open_list` спершу скидає їх (`forget_list_filters`).
- Форма відкривається у вікні без заголовка вікна: перетягують за вільне місце голови форми (`drag_point`), позначка
  незаписаних змін — на кнопці панелі задач (`.bo-task-dirty`).
- `frappe.set_route("Form", dt, "new")` лишає зайве вікно «new»; нову форму відкриває `new_doc` (як кнопка списку).
- Довідник з ієрархією відкривається у вікні `List/<doctype>/Hierarchy`; вибір зі списку в полі — у своєму вікні.
- Таблична частина: команди — панель «Команди таблиці» (`Додати`, `Скопіювати` / F9, `Видалити рядок` — для відмічених рядків).
- `frappe.request.ajax_count` може лишатися більшим за нуль; `idle()` чекає власні запити сторінки до `/api/`.
