---
id: ROZ-055
title: Зміна РРО — закриття (А3): перевірки, Z-звіт, розбіжність із чеками, повтор, офлайн
kind: integration
docs: роздріб/зміна.md
sections: Алгоритми › А3. Закриття; Поведінка полів › Номер Z-звіту, Фактичний залишок готівки, Продано готівкою…; Перевірки при записі і проведенні
depends: ROZ-054, ROZ-006, ROZ-007, ROZ-052
files: beeone_app/retail/shift_service.py, beeone_app/retail/doctype/pos_shift/pos_shift.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_055_pos_shift_close.py
---

# Зміна РРО — закриття (А3): перевірки, Z-звіт, розбіжність із чеками, повтор, офлайн

## Мета
Закриття зміни відправляє Z-звіт, фіксує підсумки та розбіжність із чеками і запускає створення звіту про роздрібні продажі.

## Що зробити
`@frappe.whitelist() close_shift(shift, counted_cash)` у `shift_service.py`:
1. Перевірки: право (`can_close_shift`, ROZ-052); немає чеків зміни зі статусом `offline_pending` / `fiscal_error` і чернеток — «Відправте офлайн-чеки або скасуйте чернетки»; `counted_cash` задано — «Введіть фактичний залишок готівки»; `counted_cash ≥ 0`.
2. `shift_state = closing`; `device.close_shift()` → Z-ключі + `z_report_no`; суми (копійки → гривні) пишуться в зміну.
3. Порівняння Z-звіту із системою: сума готівкових і карткових оплат фіскалізованих чеків зміни мінус повернення (з документів); розбіжність → повідомлення «Розбіжність між Z-звітом і чеками: готівка {x}, картка {y}» (попередження, закриття проходить), значення зберігаються для звіту (ROZ-155).
4. Успіх: `shift_state = closed`, `z_report_no`, `closed_at` = момент відповіді, `counted_cash`, `cash_difference` (ROZ-050); далі — виклик `create_retail_report(shift)` (ROZ-155).
5. `FiscalError` → `shift_state = close_error`, `provider_message`; `FiscalOffline` → залишається `closing`; повтор — той самий метод (команда «Повторити закриття»).
6. У офлайн-зміні (`fiscal_mode = offline`) закриття вимагає відновлення зв'язку.

## Тести
- [x] `test_close_ok_sets_closed_with_z_number` — емулятор → `shift_state == "closed"`, `z_report_no == "EMU-Z-0001-1"`, `closed_at` заповнено.
- [x] `test_close_requires_counted_cash` — `counted_cash=None` → «Введіть фактичний залишок готівки».
- [x] `test_close_blocked_by_offline_pending_receipt` — є чек `offline_pending` → «Відправте офлайн-чеки або скасуйте чернетки».
- [x] `test_close_blocked_by_draft_receipt` — чернетка → те саме повідомлення.
- [x] `test_close_difference_saved` — `expected_cash 1000`, `counted_cash 990` → `cash_difference == -10.00`.
- [x] `test_close_z_matches_receipts_no_warning` — Z-суми дорівнюють чекам → повідомлення про розбіжність немає.
- [x] `test_close_z_mismatch_warns_and_closes` — Z готівка 100.00 проти чеків 90.00, картка 50.00 проти 50.00 → «Розбіжність між Z-звітом і чеками: готівка 10.00, картка 0.00»; зміна закрита.
- [x] `test_close_provider_error_sets_close_error` — режим `error` → `close_error`, `provider_message` непорожнє, суми без змін.
- [x] `test_close_offline_stays_closing` — режим `offline` → `closing`.
- [x] `test_retry_after_error_succeeds` — після `close_error` режим `ok` → `closed`.
- [x] `test_close_requires_right` — касир з `can_close_shift = 0` → «У користувача немає права закривати зміну».
- [x] `test_close_creates_retail_report` — після успіху викликано `create_retail_report` (мок) один раз.
- [x] `test_close_offline_shift_needs_connection` — зміна `fiscal_mode = "offline"`, режим `offline` → залишається `closing`.

## Поза межами
Створення звіту — ROZ-155; друк — ROZ-057.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
