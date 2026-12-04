---
id: BUH-150
title: Ф1 «Баланс» — поведінка параметрів і попередження про незакриті місяці
kind: behavior
docs: бухоблік/звіт-ф1-баланс.md
sections: Поведінка параметрів; Параметри (Організація, Звітна дата)
depends: BUH-014, BUH-005
files: beeone_app/ledger/report/balance_sheet_f1/balance_sheet_f1.js, beeone_app/ledger/report/balance_sheet_f1/balance_sheet_f1_form.py
tests: beeone_app/tests/ledger/test_buh_150_f1_params_behavior.py
---

# Ф1 «Баланс» — поведінка параметрів і попередження про незакриті місяці

## Мета
Форма звітності підставляється з параметрів бухобліку; перед побудовою показується попередження, якщо не закрито періоди.

## Що зробити
1. `on_filter_change(filters, name)`: зміна `organization` або `report_date` → `statement_form` = значення з `Ledger Policy` (`policy_on`) організації на звітну дату.
2. `period_warning(filters)`: якщо за будь-який місяць звітного року до звітної дати немає проведеного закриття періоду (`Ledger Period Closing`) — текст «Закриття періоду не виконано за: {місяці}. Рядок 1420 містить незакритий фінансовий результат» (місяці через кому українськими назвами); немає незакритих — порожньо.

## Тести
- [x] `test_form_from_policy` — політика організації: `micro` → `statement_form = micro`.
- [x] `test_form_follows_date` — політика: `small` з 2026-01-01, `micro` з 2026-07-01; `report_date = 2026-09-30` → `micro`; `2026-03-31` → `small`.
- [x] `test_org_change_updates_form` — зміна організації переписує форму.
- [x] `test_warning_lists_unclosed_months` — закрито січень і лютий, `report_date = 2026-03-31` → «Закриття періоду не виконано за: березень 2026. Рядок 1420 містить незакритий фінансовий результат».
- [x] `test_warning_multiple_months` — закрито лише січень → «…за: лютий 2026, березень 2026. …».
- [x] `test_no_warning_when_all_closed` — усі місяці закриті — порожнє попередження.
- [x] `test_cancelled_closing_counts_as_unclosed` — скасоване закриття не враховується.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
