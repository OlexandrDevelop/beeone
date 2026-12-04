---
id: BUH-143
title: ОСВ по рахунку — поведінка параметра «Рахунок»
kind: behavior
docs: бухоблік/звіт-осв-по-рахунку.md
sections: Параметри і відбори › Поведінка параметрів
depends: BUH-013
files: beeone_app/ledger/report/ledger_account_trial_balance/ledger_account_trial_balance_form.py, beeone_app/ledger/report/ledger_account_trial_balance/ledger_account_trial_balance.js
tests: beeone_app/tests/ledger/test_buh_143_osva_params_behavior.py
---

# ОСВ по рахунку — поведінка параметра «Рахунок»

## Мета
Зміна рахунку перебудовує групування, відбори, кількість і валюту.

## Що зробити
1. `on_account_change(filters)`: `levels` = субконто нового рахунку по порядку («Субрахунки» першим, якщо рахунок груповий); `subconto_filters` очищуються від видів, яких немає в новому рахунку; `with_quantity` = кількісний рахунок; `currency` очищується, якщо рахунок не валютний.
2. `@choice` для `levels`: лише види субконто вибраного рахунку, «Субрахунки», «Валюта».

## Тести
- [x] `test_levels_from_account` — 361 → `levels` = [counterparty, contract, settlement_document].
- [x] `test_levels_group_starts_with_subaccounts` — 36 → `levels` починається з «Субрахунки».
- [x] `test_filters_pruned` — відбір по «Склади» при переході 281 → 361 очищено.
- [x] `test_quantity_flag` — 281 → `with_quantity = True`; 361 → `False`.
- [x] `test_currency_cleared` — `currency = USD` для 312; перехід на 311 → порожня.
- [x] `test_levels_choice_restricted` — рівень «Номенклатура» для 361 недоступний.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
