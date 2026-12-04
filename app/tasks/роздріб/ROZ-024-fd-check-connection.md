---
id: ROZ-024
title: Фіскальний пристрій — команди «Перевірити з'єднання» і «X-звіт»
kind: integration
docs: роздріб/фіскальні-пристрої.md
sections: Поведінка полів › Фіскальний номер, Стан зв'язку, Остання перевірка зв'язку; Форми
depends: ROZ-002, ROZ-030, ROZ-023
files: beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting.py, beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting.js, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_024_fd_check_connection.py
---

# Фіскальний пристрій — команди «Перевірити з'єднання» і «X-звіт»

## Мета
Адміністратор перевіряє зв'язок з провайдером і бачить стан та час перевірки; порожні `fiscal_number` і `serial_number` заповнюються з відповіді.

## Що зробити
1. `@frappe.whitelist() check_connection(name)` (право «Адміністратор»/«Керівник»): будує пристрій `resolve_device(setting)` (ROZ-030), викликає `ping()` (відкриває X-звіт або службовий запит провайдера, **зміну не відкриває**).
2. Успіх: `connection_state = "online"`, `last_check = now`, порожнє `fiscal_number` заповнюється з відповіді, порожнє `serial_number` — так само; повертає `{ok: true, connection_state}`.
3. `FiscalOffline` → `connection_state = "offline"`, `last_check = now`, повертає `{ok: false, message: "Немає зв'язку з сервером ПРРО"}`; `FiscalError` → `connection_state` не змінюється, `last_check = now`, повертає `{ok: false, message: <текст без секретів>}`.
4. `@frappe.whitelist() x_report(name)`: лише для пристрою з відкритою зміною каси; повертає ключі `Z_KEYS` з `device.x_report()`; без відкритої зміни — «Спершу відкрийте зміну».
5. Кнопки «Перевірити з'єднання», «X-звіт» у `fiscal_device_setting.js`.

## Тести
Пристрій емулятор; режим емулятора задається `frappe.flags.fiscal_emulator_mode`.
- [x] `test_ping_ok_sets_online` — режим `ok` → `connection_state == "online"`, `last_check` = зафіксований «зараз» (2026-03-15 10:00:00).
- [x] `test_ping_fills_empty_numbers` — `ping()` повертає `{fiscal_number: "4000999111", serial_number: "SN-77"}`; порожні поля заповнені.
- [x] `test_ping_keeps_existing_numbers` — наявний `fiscal_number` не перезаписується.
- [x] `test_ping_offline` — режим `offline` → `connection_state == "offline"`, повідомлення «Немає зв'язку з сервером ПРРО».
- [x] `test_ping_error_keeps_state` — режим `error` → стан без змін, `last_check` оновлено, повідомлення не містить `license_key`.
- [x] `test_ping_does_not_open_shift` — після `check_connection` у емуляторі `shift_open == False`.
- [x] `test_check_connection_requires_manager_role` — «Касир» → `PermissionError`.
- [x] `test_x_report_requires_open_shift` — «Спершу відкрийте зміну».
- [x] `test_x_report_returns_z_keys` — з відкритою зміною повертає словник з усіма ключами `Z_KEYS`, нульові.

## Поза межами
Створення фактичної зміни — ROZ-053.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
