---
id: BUH-168
title: Ф2 — розшифровка, перевірки правильності, друкована форма
kind: report
docs: бухоблік/звіт-ф2-фінансові-результати.md
sections: Розшифровка; Оформлення; Перевірка правильності
depends: BUH-164, BUH-165
needs: компанія/організації.md, компанія/відповідальні-особи.md
files: beeone_app/ledger/report/income_statement_f2/income_statement_f2.py, beeone_app/ledger/report/income_statement_f2/checks.py, beeone_app/ledger/print_format/income_statement_f2/income_statement_f2.html, beeone_app/ledger/print_format/income_statement_f2/income_statement_f2.json
tests: beeone_app/tests/ledger/test_buh_168_f2_drill_checks_print.py
---

# Ф2 — розшифровка, перевірки правильності, друкована форма

## Мета
Суми розшифровуються в журнал проводок/ОСВ по рахунку; перевірки та друк за формою.

## Що зробити
1. Розшифровка: сума рядка → `Ledger Journal` за рахунками формули і періодом, без проводок закриття (`exclude_corr_account = 79`); розділ III → `Ledger Account Trial Balance` за рахунками витрат з групуванням за статтями.
2. Перевірки: 2090 − 2095 = 2000 − 2050; 2350 − 2355 = 2290 − 2295 − 2300 + 2305; після К4 за всі місяці: 2350 − 2355 = Σ(Кт 79 − Дт 79) у кореспонденції з рахунками класів 7 і 9; чистий результат за рік = зміна 1420 Ф1.
3. Друк: шапка (дата, підприємство, ЄДРПОУ), період «за {I квартал / півріччя / 9 місяців / рік} {рік}», одиниця виміру, розділи I–IV, підписи «Керівник», «Головний бухгалтер»; витрати і збитки у дужках; лише українською; Excel/PDF.

## Тести
- [x] `test_drill_journal_filters` — рядок 2000 → журнал: рахунки Кт 701, 702, 703, період, виключення кореспонденції 79.
- [x] `test_drill_section3` — рядок 2505 → ОСВ по рахунку з групуванням за статтями.
- [x] `test_identity_gross` — 2090 − 2095 = 2000 − 2050 на наборі даних.
- [x] `test_identity_net` — 2350 − 2355 = 2290 − 2295 − 2300 + 2305.
- [x] `test_equals_79_turnover_after_k4` — після К4: чистий результат = обороти 79 у кореспонденції з класами 7, 9.
- [x] `test_equals_1420_change` — чистий результат року = зміна 1420 у Ф1.
- [x] `test_print_header_period` — друк: «за 9 місяців 2026».
- [x] `test_print_brackets` — витрати 600 друкуються «(600)».
- [x] `test_print_signatures` — підписи «Керівник», «Головний бухгалтер».
- [x] `test_print_ukrainian_only` — друк `uk` при `en`.
- [x] `test_export` — xlsx/pdf не падає.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
