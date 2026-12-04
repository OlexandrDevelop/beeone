---
id: BUH-141
title: ОСВ — кількість та валюти
kind: report
docs: бухоблік/звіт-осв.md
sections: Колонки (Кількість, Валютна сума); Параметри (Валюта, Кількість)
depends: BUH-139
needs: компанія/організації.md
files: beeone_app/ledger/report/ledger_trial_balance/ledger_trial_balance.py
tests: beeone_app/tests/ledger/test_buh_141_osv_quantity_currency.py
---

# ОСВ — кількість та валюти

## Мета
У ОСВ можна показати кількісні колонки для кількісних рахунків і рядки за валютами для валютних.

## Що зробити
1. `with_quantity`: для кількісних рахунків 6 колонок `opening_qty_dr` … `closing_qty_cr` (15,3); сума в межах рахунку, не входить у загальний підсумок.
2. `by_currency`: для валютних рахунків під рядком рахунку рядки за валютами з 6 колонками `opening_cur_dr` … `closing_cur_cr` (15,2); підсумку немає (лише в рядку валюти).

## Тести
- [x] `test_quantity_columns` — 281: опенінг 10, Дт 5, Кт 3 → `opening_qty_dr = 10`, оборот 5/3, `closing_qty_dr = 12`.
- [x] `test_quantity_not_in_grand_total` — рядок «Разом» не містить кількості.
- [x] `test_quantity_hidden_by_default` — без прапорця колонок кількості немає.
- [x] `test_currency_rows` — 312: USD 100 і EUR 50 → під рахунком 2 рядки з валютними сумами.
- [x] `test_currency_no_total` — рядок «Разом» без валютних сум.
- [x] `test_currency_hidden_for_non_currency` — для 311 рядків валют немає.
- [x] `test_currency_closing_formula` — closing_cur = opening_cur + Дт − Кт.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
