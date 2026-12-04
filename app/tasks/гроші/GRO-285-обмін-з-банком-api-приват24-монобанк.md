---
id: GRO-285
title: Обмін з банком — API-формати Приват24 (AutoClient) і Монобанк: виписка за період, ліміти частоти, оновлення статусів
kind: integration
docs: гроші/обмін-з-банком.md
sections: Режими (Оновлення статусів); Параметри обробки › Період з/по; Алгоритм вивантаження п. 4; Налаштування обміну рахунку; Відкриті питання (Монобанк: 1 запит за 60 с)
depends: GRO-283, GRO-290, GRO-014
needs: адміністрування/правила-обміну.md
files: beeone_app/money/bank_exchange/parsers/privat24.py, beeone_app/money/bank_exchange/parsers/monobank.py, beeone_app/money/bank_exchange/rate_limit.py, beeone_app/money/bank_exchange/refresh_status.py
tests: beeone_app/tests/money/test_gro_285_bank_api.py
---

# Обмін з банком — API Приват24 і Монобанк

## Мета
Виписка за період для Приват24 (AutoClient API) та Монобанк (API) завантажується тим самим конвеєром (GRO-283); режим `refresh_status` за розкладом оновлює стани доручень і підтягує нові операції.

## Що зробити
1. `parsers/privat24.py` — запит AutoClient API за період `period_from`…`period_to`, обмежений 90 днями (`get_format`); ключ береться з `options` правила (`access_token`; Password). Відповідь → рядки (`external_id` = ідентифікатор операції банку `REF`+`REFN`; суми «+» надходження, «−» списання).
2. `parsers/monobank.py` — запит `statement/{account}/{from}/{to}` до API Монобанк; період ≤ 31 день; токен — `options.access_token`; суми в копійках ділити на 100; `external_id` = `id` операції; `counterparty_name` = `description`/`counterName`, `counterparty_iban` = `counterIban`, `counterparty_code` = `counterEdrpou`.
3. `rate_limit.py`: Монобанк — не частіше 1 запиту за 60 с на рахунок (зберігається час останнього запиту в кеші за ключем рахунку); якщо інтервал не минув, обробка не викликає API, а відкладає: статус запуску `Partial`, повідомлення «Монобанк API: повторний запит можливий через {n} с», розклад (`run_due`) повторить при наступному запуску.
4. `refresh_status.py` (`refresh_status(rule_name)`, режим `refresh_status`, викликається `run_due` за розкладом правила): для API-форматів — (а) завантажує нові операції за період від дати останнього завантаження до сьогодні тим самим конвеєром; (б) для доручень рахунку в стані «Передано в банк» запитує статус: «прийнято» — стан не змінюється (чекає виписки), «відхилено» — стан `rejected`. Стан `paid` ставить лише створене за випискою списання (GRO-287); `refresh_status` сам `paid` не ставить.
5. Помилки API (HTTP 4xx/5xx, час очікування 20 с) → відкат конвеєра, статус `Failed`, причина без токена.
6. Парсери підключаються до реєстру GRO-283 під ключами `privat24`, `monobank`. У тестах HTTP підміняється (мок).

## Тести
- [x] `test_monobank_parses_response` — відповідь `[{id:'a1', time:1773561600, description:'ТОВ Ромашка', amount:150025, counterEdrpou:'32855961', counterIban:'UA…'}]` → рядок `amount == 1500.25`, `external_id == 'a1'`, `counterparty_code == '32855961'`.
- [x] `test_monobank_negative_amount` — `amount: -50000` → `-500.00`.
- [x] `test_monobank_period_max_31` — запит на 32 дні відхиляється GRO-282 до звернення в API (API не викликано).
- [x] `test_monobank_request_url_and_token` — запит іде на `statement/<account>/<from>/<to>` із заголовком `X-Token` із `options.access_token`.
- [x] `test_monobank_rate_limit_blocks_second_call` — два запуски поспіль для одного рахунку: другий не викликає API, статус `Partial`, повідомлення «Монобанк API: повторний запит можливий через 59 с» (за мок-часом +1 с).
- [x] `test_monobank_rate_limit_after_60s` — через 61 с запит дозволений.
- [x] `test_monobank_rate_limit_per_account` — інший рахунок не блокується.
- [x] `test_privat24_parses_response` — відповідь AutoClient з 2 операціями → 2 рядки з `external_id` з `REF`+`REFN`, правильними знаками.
- [x] `test_privat24_period_max_90` — 91 день відхиляється, 90 — дозволено.
- [x] `test_api_error_rolls_back` — HTTP 500 на другій сторінці → жодного рядка, `Failed`.
- [x] `test_token_not_in_log` — токен відсутній у журналі при помилці 401.
- [x] `test_timeout_20s` — мок з відповіддю довше 20 с → `Failed`, причина «Час очікування відповіді банку вичерпано».
- [x] `test_refresh_status_loads_new_operations` — `refresh_status` для `monobank` підтягує нові операції за період після останнього завантаження.
- [x] `test_refresh_status_rejected_order` — доручення `sent`, API повертає «відхилено» → `order_state == 'rejected'`.
- [x] `test_refresh_status_accepted_unchanged` — «прийнято» → стан `sent`.
- [x] `test_refresh_status_never_sets_paid` — жодна відповідь API не ставить `paid`.
- [x] `test_parsers_registered` — реєстр має парсери `privat24` і `monobank`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с; реальні мережеві виклики в тестах заборонені.

## Поза межами
Файлові формати (GRO-284); вивантаження платежів в API (GRO-288).
