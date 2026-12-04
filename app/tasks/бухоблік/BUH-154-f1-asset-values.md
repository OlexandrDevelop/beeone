---
id: BUH-154
title: Ф1 «Баланс» — значення рядків активу на прикладах
kind: report
docs: бухоблік/звіт-ф1-баланс.md
sections: Рядки (повна форма) — актив
depends: BUH-153
needs: компанія/організації.md
files: beeone_app/ledger/report/balance_sheet_f1/balance_sheet_f1.py
tests: beeone_app/tests/ledger/test_buh_154_f1_asset_values.py
---

# Ф1 «Баланс» — значення рядків активу на прикладах

## Мета
Звіт повертає рядки активу з правильними сумами для типових залишків.

## Що зробити
1. `execute(filters)` будує рядки з каталогів (BUH-151, 152), рахує обидві колонки, віддає `(columns, data)` з рядками «Усього за розділом» і «Баланс»; за `unit` = «грн» суми з копійками, за «тис. грн» — BUH-156.

## Тести
- [x] `test_fixed_assets_net` — 10 Дт 1000, 11 Дт 200, 131 Кт 300, 132 Кт 50 → 1011 = 1200, 1012 = 350, 1010 = 850.
- [x] `test_intangibles_net` — 12 Дт 400, 133 Кт 100 → 1000 = 300.
- [x] `test_capital_investments` — 152 Дт 700 → 1005 = 700.
- [x] `test_inventories` — 201 Дт 100, 22 Дт 20 → 1101 = 120; 23 Дт 50, 91 Дт 30 → 1102 = 80; 26 Дт 70 → 1103; 281 Дт 200, 282 Дт 100 → 1104 = 300; 1100 = 120 + 80 + 70 + 300 = 570.
- [x] `test_receivables_trade` — 361 контрагент А Дт 300 і 38 Кт 20 → 1125 = 280.
- [x] `test_receivables_advances` — 371 Дт 150; 631 контрагент Б Дт 40 → 1130 = 190.
- [x] `test_receivables_budget` — 641 vat Дт 60, 651 Дт 10 → 1135 = 70; 641 income_tax Дт 25 → 1136 = 25 і входить у 1135.
- [x] `test_other_receivables` — 372 працівник Дт 30, 375 Дт 5, 685 контрагент Дт 7 → 1155 = 42.
- [x] `test_cash` — 30 Дт 100, 31 Дт 400, 33 Дт 50 → 1165 = 550; 1166 = 100; 1167 = 400.
- [x] `test_deferred_and_other_current` — 39 Дт 60 → 1170 = 60; 643 Дт 90 → 1190 = 90.
- [x] `test_section_totals` — 1095 = 1000 + 1005 + 1010; 1195 = Σ перелічених; 1300 = 1095 + 1195 + 1200.
- [x] `test_zero_rows_shown_as_zero` — 1015, 1200 присутні з нулями.
- [x] `test_opening_and_closing_independent` — різні суми в `opening` і `closing`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Пасив — BUH-155.
