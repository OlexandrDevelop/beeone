---
id: ROZ-089
title: Чек — друковані форми: фіскальний чек і внутрішня копія
kind: print
docs: роздріб/чек.md
sections: Друковані форми
depends: ROZ-080
files: beeone_app/retail/print_format/pos_receipt_fiscal/pos_receipt_fiscal.json, beeone_app/retail/print_format/pos_receipt_copy/pos_receipt_copy.json, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_089_pos_receipt_print.py
---

# Чек — друковані форми: фіскальний чек і внутрішня копія

## Мета
Фіскальний чек містить обов'язкові дані провайдера, QR і ПДВ за групами; внутрішня копія позначена «Не фіскальний документ».

## Що зробити
1. Print Format `fiscal_receipt`: фіскальний номер РРО (з пристрою), номер і час чека, касир, рядки (назва, кількість × ціна, знижка, сума), ПДВ за групами (А/Б/В/Г: база, ПДВ), оплата готівка/картка, решта, фіскальний код, QR-код (`fiscal_qr` через `qr` платформи); у тестовому режимі пристрою (`test_mode`) — позначка «ТЕСТ»; для провайдера з електронним чеком і `receipt_email` — рядок «Електронний чек надіслано на {e-mail}».
2. Print Format `receipt_copy`: рядки, підсумки, касир; позначка «Не фіскальний документ».
3. Суми у форматі `1 234,50`.

## Тести
- [x] `test_fiscal_receipt_contains_codes` — HTML містить фіскальний номер пристрою, `fiscal_code`, час.
- [x] `test_fiscal_receipt_vat_by_group` — рядки 20 % (120.00, ПДВ 20.00) і «Без ПДВ» (30.00) → «А» база «100,00» ПДВ «20,00», «Г» база «30,00».
- [x] `test_fiscal_receipt_has_qr` — є зображення QR з вмістом `fiscal_qr`.
- [x] `test_fiscal_receipt_payments_and_change` — готівка 137.50 за отримано 200 → «Решта: 62,50».
- [x] `test_test_mode_banner` — `test_mode = 1` → «ТЕСТ».
- [x] `test_email_line` — `receipt_email = "a@b.ua"` → «Електронний чек надіслано на a@b.ua».
- [x] `test_copy_marked_not_fiscal` — копія містить «Не фіскальний документ».
- [x] `test_copy_has_cashier_and_totals`.
- [x] `test_amount_format` — 1234.5 → «1 234,50».
- [x] `test_print_blocked_for_draft` — для чернетки фіскальна форма недоступна: «Чек не фіскалізовано».

## Поза межами
Друк Z-звіту — ROZ-057.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
