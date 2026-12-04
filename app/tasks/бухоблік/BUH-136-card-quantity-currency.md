---
id: BUH-136
title: Картка рахунку — колонки кількості та валюти
kind: report
docs: бухоблік/звіт-картка-рахунку.md
sections: Колонки (Кількість Дт/Кт, Валютна сума); Параметри (Валюта, Кількість)
depends: BUH-135
files: beeone_app/ledger/report/ledger_account_card/ledger_account_card.py
tests: beeone_app/tests/ledger/test_buh_136_card_quantity_currency.py
---

# Картка рахунку — колонки кількості та валюти

## Мета
Для кількісних і валютних рахунків картка показує кількість і валютні суми з наростаючим сальдо.

## Що зробити
1. `with_quantity`: колонки `qty_dr`, `qty_cr`, `running_qty` (15,3), сальдо кількості на початок з `acc_balance`.
2. `currency` заповнена (лише валютні рахунки): рядки лише цієї валюти; колонки `cur_dr`, `cur_cr`, `running_cur` (15,2), сальдо у валюті на початок.
3. Підсумковий рядок оборотів містить суми `qty_dr`, `qty_cr`, `cur_dr`, `cur_cr`.

## Тести
- [x] `test_quantity_columns_for_281` — 281: Дт 5 шт, Кт 2 шт → `running_qty` 3,000 після двох рядків.
- [x] `test_quantity_opening` — до періоду залишок 10 шт → сальдо кількості на початок 10,000.
- [x] `test_quantity_hidden_when_off` — `with_quantity = False` — колонок кількості немає.
- [x] `test_currency_filter_only_selected` — 312: проводки USD і EUR; `currency = USD` → лише USD.
- [x] `test_currency_running_balance` — USD: Дт 100, Кт 30 → `running_cur` 70,00.
- [x] `test_currency_not_allowed_for_non_currency` — `currency` для 311 → помилка «Рахунок 311 не веде валютний облік».
- [x] `test_turnover_row_totals_quantity` — рядок оборотів містить Σ кількостей.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
