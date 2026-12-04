---
id: BUH-134
title: Картка рахунку — поведінка параметра «Рахунок»
kind: behavior
docs: бухоблік/звіт-картка-рахунку.md
sections: Параметри і відбори › Поведінка (Рахунок — при зміні)
depends: BUH-011
files: beeone_app/ledger/report/ledger_account_card/ledger_account_card.js, beeone_app/ledger/report/ledger_account_card/ledger_account_card_form.py
tests: beeone_app/tests/ledger/test_buh_134_card_params_behavior.py
---

# Картка рахунку — поведінка параметра «Рахунок»

## Мета
Зміна рахунку підлаштовує відбори субконто, кількість і валюту.

## Що зробити
1. `on_account_change(filters, account)`: відбори субконто, яких немає в новому рахунку, очищуються; `with_quantity` = кількісний рахунок; `currency` очищується для невалютного; `corr_account` лишається.
2. `@choice` для значень `subconto_filters`: за типом виду субконто, не позначені на видалення.

## Тести
- [x] `test_subconto_filters_pruned` — відбір по «Договори» при зміні рахунку 361 → 281 очищено; по «Номенклатура» — не було, лишається порожнім.
- [x] `test_subconto_filter_kept_if_present` — відбір по «Контрагенти» при зміні 361 → 631 лишається.
- [x] `test_with_quantity_follows_account` — 281 → `with_quantity = True`; 361 → `False`.
- [x] `test_currency_cleared_for_non_currency` — `currency = USD` для 312; зміна на 311 → порожня.
- [x] `test_choice_value_by_kind` — для виду «Склади» пропонуються Business Unit, без позначених на видалення.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
