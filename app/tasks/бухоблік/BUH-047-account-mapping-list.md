---
id: BUH-047
title: Рахунки обліку — форма списку з вкладками за призначеннями
kind: list
docs: бухоблік/рахунки-обліку.md
sections: Хто пише; Форма запису › Призначення (відкриття списку з вкладками)
depends: BUH-003, BUH-043
files: beeone_app/ledger/doctype/ledger_account_mapping/ledger_account_mapping_list.js, beeone_app/ledger/doctype/ledger_account_mapping/ledger_account_mapping_list.py
tests: beeone_app/tests/ledger/test_buh_047_account_mapping_list.py
---

# Рахунки обліку — форма списку з вкладками за призначеннями

## Мета
Список «Рахунки обліку» відкривається з вкладками за призначеннями; створення з вкладки підставляє призначення.

## Що зробити
1. Серверна функція `mapping_tabs()` → 8 вкладок у порядку `ACCOUNT_PURPOSE` з українськими назвами і кількістю записів.
2. Колонки списку: «Призначення», «Організація», «Об'єкт обліку» (заголовок за вкладкою), «Склад», «Рахунок», «Рахунок у валюті», «Елемент витрат».
3. Відбір за вкладкою = `account_purpose`; створення з вкладки передає `account_purpose` в `on_create` (BUH-043).
4. Групове видалення записів — лише Бухгалтер, Адміністратор.

## Тести
- [x] `test_eight_tabs_in_order` — `mapping_tabs()` повертає 8 вкладок у порядку stock, revenue, cost_of_sales, consigned_stock, settlements, advances, income_expense, payroll_expense.
- [x] `test_tab_counts` — два записи `stock` і один `revenue` → кількості 2 і 1.
- [x] `test_tab_filter` — відбір вкладки «Дохід від реалізації» повертає лише записи `revenue`.
- [x] `test_columns_order` — колонки списку в порядку з опису.
- [x] `test_create_from_tab_sets_purpose` — `new(..., account_purpose="advances")` зберігає призначення вкладки.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Поведінка полів — BUH-043.
