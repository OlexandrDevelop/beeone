---
id: ROZ-054
title: Зміна РРО — X-звіт (А2): знімок сум із фіскального пристрою
kind: integration
docs: роздріб/зміна.md
sections: Алгоритми › А2. X-звіт; Поведінка полів › Продано готівкою … Кількість повернень
depends: ROZ-053
files: beeone_app/retail/shift_service.py, beeone_app/retail/doctype/pos_shift/pos_shift.js, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_054_pos_shift_xreport.py
---

# Зміна РРО — X-звіт (А2): знімок сум із фіскального пристрою

## Мета
Команда «X-звіт» оновлює у зміні знімок продажів, повернень і службових сум, не закриваючи зміну.

## Що зробити
`@frappe.whitelist() x_report(shift) -> dict` у `shift_service.py`:
1. Лише для зміни `open`; інакше «Зміна не відкрита».
2. `device.x_report()` → ключі `Z_KEYS` (копійки; лічильники); переводить копійки в гривні (`from_minor`) і записує у `sell_cash`, `sell_card`, `return_cash`, `return_card`, `service_in`, `service_out`, `receipts_count`, `returns_count`; перераховує `expected_cash` (ROZ-050).
3. Зміна не закривається, `shift_state` лишається `open`; оновлення записується без проходження перевірок «закритої» зміни.
4. Помилка/офлайн: знімок не змінюється; `provider_message` = текст помилки без секретів.

## Тести
- [x] `test_x_report_updates_snapshot` — емулятор зі збереженими продажами (чек готівка 2500, картка 1500) → `sell_cash == 25.00`, `sell_card == 15.00`, `receipts_count == 1`.
- [x] `test_x_report_converts_minor_units` — `service_in` 5000 → `50.00`.
- [x] `test_x_report_recalculates_expected_cash` — `opening 100`, `sell_cash 25`, `service_in 50` → `expected_cash == 175.00`.
- [x] `test_x_report_keeps_open` — після виклику `shift_state == "open"`.
- [x] `test_x_report_requires_open_shift` — «Зміна не відкрита».
- [x] `test_x_report_error_keeps_snapshot_and_writes_message` — режим `error` → суми без змін, `provider_message` непорожнє.
- [x] `test_x_report_offline` — режим `offline` → «Немає зв'язку з сервером ПРРО»; суми без змін.

## Поза межами
Друкована форма X-звіту — ROZ-057.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
