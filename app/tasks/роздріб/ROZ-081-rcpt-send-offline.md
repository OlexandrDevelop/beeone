---
id: ROZ-081
title: Чек — відправлення офлайн-чеків (А5): регламентне завдання і команда в РМК
kind: integration
docs: роздріб/чек.md
sections: Алгоритми › А5 Відправлення офлайн-чеків; Статуси
depends: ROZ-080
files: beeone_app/retail/fiscalization.py, beeone_app/retail/tasks.py
tests: beeone_app/tests/retail/test_roz_081_pos_receipt_send_offline.py
---

# Чек — відправлення офлайн-чеків (А5): регламентне завдання і команда в РМК

## Мета
Чеки «Очікує відправки» надсилаються провайдеру по черзі за часом; після успіху стають «Фіскалізовано».

## Що зробити
1. `@frappe.whitelist() send_offline_receipts(pos_register) -> {sent, failed, remaining}`: чеки каси зі статусом `offline_pending` у порядку `posting_date`+`posting_time`; для кожного повторний `sell` з тим самим `id` (`receipt_uid`) і `created_at`; успіх → `fiscal_code`, `fiscal_datetime`, `fiscal_qr` оновлюються (локальний код замінюється), статус `fiscalized`, `fiscal_mode` лишається `offline`, рухи не переписуються.
2. `FiscalOffline` — зупиняє обхід (зв'язку немає), решта лишається; `FiscalError` по чеку — чек лишається `offline_pending`, `provider_message` заповнюється, обхід триває.
3. `beeone_app/retail/tasks.py`: `send_all_offline_receipts()` (кожні 5 хвилин) — для всіх кас з такими чеками.
4. Закриття зміни блокується, поки такі чеки є (ROZ-055).

## Тести
- [x] `test_sends_in_time_order` — три чеки з різним часом → виклики `sell` у порядку часу.
- [x] `test_success_marks_fiscalized_replaces_code` — локальний «OFF-…» замінено кодом емулятора.
- [x] `test_mode_stays_offline`.
- [x] `test_no_new_movements_written` — кількість рухів регістрів чека не змінилась.
- [x] `test_connection_lost_stops` — режим `offline` → `sent == 0`, `remaining == 3`.
- [x] `test_error_on_one_receipt_continues` — другий чек отримує `FiscalError` (одноразово), перший і третій відправлені, другий `offline_pending` з `provider_message`.
- [x] `test_same_uid_and_created_at_sent` — `id` і `created_at` збігаються з оригіналом.
- [x] `test_job_processes_all_registers` — `send_all_offline_receipts()` обробляє чеки двох кас.
- [x] `test_no_pending_returns_zero` — `{sent: 0, failed: 0, remaining: 0}`.

## Поза межами
Закриття зміни — ROZ-055.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
