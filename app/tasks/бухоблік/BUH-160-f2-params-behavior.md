---
id: BUH-160
title: Ф2 «Фінансові результати» — поведінка параметрів
kind: behavior
docs: бухоблік/звіт-ф2-фінансові-результати.md
sections: Поведінка параметрів (як у Ф1)
depends: BUH-015, BUH-005
files: beeone_app/ledger/report/income_statement_f2/income_statement_f2.js, beeone_app/ledger/report/income_statement_f2/income_statement_f2_form.py
tests: beeone_app/tests/ledger/test_buh_160_f2_params_behavior.py
---

# Ф2 «Фінансові результати» — поведінка параметрів

## Мета
Форма звітності підставляється з параметрів бухобліку на звітну дату.

## Що зробити
1. `on_filter_change(filters, name)`: зміна `organization` або `report_date` → `statement_form` = значення `Ledger Policy` на звітну дату (як `balance_sheet_f1`).

## Тести
- [x] `test_form_from_policy` — політика `micro` → `statement_form = micro`.
- [x] `test_form_follows_date` — політика: `small` з 2026-01-01, `micro` з 2026-07-01; 30.09.2026 → `micro`.
- [x] `test_org_change_updates` — зміна організації переписує форму.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
