---
id: ROZ-053
title: Зміна РРО — відкриття зміни (А1): виклик open_shift провайдера, помилки, офлайн
kind: integration
docs: роздріб/зміна.md
sections: Алгоритми › А1. Відкриття; Поведінка полів › Номер зміни у провайдера, Режим
depends: ROZ-004, ROZ-030, ROZ-050, ROZ-051, ROZ-052
files: beeone_app/retail/shift_service.py, beeone_app/retail/doctype/pos_shift/pos_shift.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_053_pos_shift_open.py
---

# Зміна РРО — відкриття зміни (А1): виклик open_shift провайдера, помилки, офлайн

## Мета
Команда «Відкрити зміну» створює документ зміни тільки після успішної відповіді провайдера.

## Що зробити
`@frappe.whitelist() open_shift(pos_register) -> {name, shift_id}` у `shift_service.py`:
1. Перевірки з ROZ-051 (касир, відсутність відкритої зміни, незакрита минула > `shift_max_hours`).
2. Пристрій каси: `resolve_device(register.fiscal_device)`; `device.open_shift()` → `{shift_id, opened_at}`.
3. Створює `POS Shift`: `shift_id`, дата й час = `opened_at` (час сервера, якщо відповідь не містить), `opening_cash` — залишок регістра, `shift_state = "open"`, `fiscal_mode = "online"`.
4. `FiscalError` — зміна не створюється, помилка касиру з текстом провайдера без секретів; `provider_message` в документ не пишеться (документа немає).
5. `FiscalOffline` — якщо `allow_offline` пристрою: зміна створюється з `fiscal_mode = "offline"`, `shift_id` порожній; інакше помилка «Немає зв'язку з сервером ПРРО».
6. Відкриття не потребує введення початкового залишку (береться з регістра).

## Тести
Емулятор; режим — `frappe.flags.fiscal_emulator_mode`.
- [x] `test_open_creates_shift_with_provider_id` — режим `ok` → зміна `open`, `shift_id == "EMU-0001-1"`.
- [x] `test_open_uses_register_balance` — залишок 250,00 → `opening_cash == 250.00`.
- [x] `test_open_error_creates_nothing` — режим `error` → `FiscalError`, документів `POS Shift` не додалося.
- [x] `test_open_offline_not_allowed` — режим `offline`, `allow_offline = 0` → «Немає зв'язку з сервером ПРРО», зміни немає.
- [x] `test_open_offline_allowed` — `allow_offline = 1` → зміна з `fiscal_mode == "offline"`, `shift_id` порожній.
- [x] `test_open_blocked_when_open_exists` — «На касі „Каса Центр“ уже відкрито зміну ЗМ-0001» (до виклику провайдера: у емуляторі `shift_open` лишається False).
- [x] `test_open_requires_cashier_role` — користувач не з ТЧ «Касири» → «Користувач не є касиром каси „Каса Центр“».
- [x] `test_open_message_has_no_secrets` — помилка провайдера з ключем → у повідомленні `***`.

## Поза межами
X-звіт і закриття — ROZ-054, ROZ-055.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
