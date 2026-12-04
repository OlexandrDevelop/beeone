---
id: ROZ-057
title: Зміна РРО — друковані форми «X-звіт» і «Z-звіт»
kind: print
docs: роздріб/зміна.md
sections: Друковані форми
depends: ROZ-004, ROZ-054
files: beeone_app/retail/print_format/pos_shift_x_report/pos_shift_x_report.json, beeone_app/retail/print_format/pos_shift_z_report/pos_shift_z_report.json, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_057_pos_shift_print.py
---

# Зміна РРО — друковані форми «X-звіт» і «Z-звіт»

## Мета
З форми зміни друкуються знімок X-звіту і підсумок Z-звіту; Z-звіт — лише українською.

## Що зробити
1. Print Format `x_report`: каса, магазин, касир, відкрито, продажі готівка/картка, повернення, внесення, видача, кількість чеків і повернень, час знімка.
2. Print Format `z_report`: те саме плюс номер Z-звіту, закрито, ПДВ за ставками (з чеків зміни: база й ПДВ за групами 20 %, 7 %, 0 %, без ПДВ), розрахунковий і фактичний залишок готівки, розбіжність; формується лише українською незалежно від мови користувача; доступний лише для закритої зміни.
3. Суми — формат `1 234,50`.

## Тести
Друк через `frappe.get_print` у тестах.
- [x] `test_x_report_contains_totals` — зміна з `sell_cash 25`, `sell_card 15`, `receipts_count 1` → у HTML «25,00», «15,00», «1».
- [x] `test_x_report_title_and_register` — заголовок «X-звіт», назва каси й касир.
- [x] `test_z_report_has_number_and_difference` — `z_report_no «Z-17»`, `cash_difference -10` → «Z-17», «-10,00».
- [x] `test_z_report_vat_by_rates` — чеки з ПДВ 20 % (сума 120,00, ПДВ 20,00) → рядок «20 %» з базою «100,00» і ПДВ «20,00».
- [x] `test_z_report_always_ukrainian` — мова користувача `en` → текст «Z-звіт».
- [x] `test_z_report_only_for_closed` — для відкритої зміни — помилка «Z-звіт доступний лише для закритої зміни».
- [x] `test_amount_format` — 1234.5 → «1 234,50».

## Поза межами
Фіскальний чек — ROZ-089.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
