---
id: BUH-145
title: ОСВ по рахунку — кількість і валютні суми
kind: report
docs: бухоблік/звіт-осв-по-рахунку.md
sections: Колонки (Кількість, Валютна сума); Параметри (Валюта, Кількість)
depends: BUH-144
needs: компанія/організації.md
files: beeone_app/ledger/report/ledger_account_trial_balance/ledger_account_trial_balance.py
tests: beeone_app/tests/ledger/test_buh_145_osva_quantity_currency.py
---

# ОСВ по рахунку — кількість і валютні суми

## Мета
Для кількісних і валютних рахунків додаються колонки кількості й валюти.

## Що зробити
1. `with_quantity`: 6 колонок `opening_qty_dr` … `closing_qty_cr` (15,3), сума по рівнях.
2. `currency` заповнена (лише валютні рахунки): тільки ця валюта, 6 колонок `opening_cur_dr` … `closing_cur_cr` (15,2); також для рівня «Валюта» у `levels`; сума в межах однієї валюти.

## Тести
- [x] `test_quantity_by_warehouse_item` — 281: склади-номенклатура; кількість 10 → 8 після обороту Кт 2.
- [x] `test_quantity_levels_sum` — підсумок складу = Σ кількостей номенклатури.
- [x] `test_currency_filter` — 312 з USD і EUR; `currency = USD` — лише USD.
- [x] `test_currency_level` — рівень «Валюта» дає окремі групи USD, EUR.
- [x] `test_currency_not_for_non_currency` — `currency` для 311 → «Рахунок 311 не веде валютний облік».
- [x] `test_no_quantity_columns_for_non_quantity` — для 361 без прапорця колонок немає.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
