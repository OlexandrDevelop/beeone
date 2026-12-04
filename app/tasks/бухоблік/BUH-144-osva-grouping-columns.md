---
id: BUH-144
title: ОСВ по рахунку — групування за субконто, сальдо й обороти
kind: report
docs: бухоблік/звіт-осв-по-рахунку.md
sections: Групування; Колонки (показники)
depends: BUH-013
needs: компанія/організації.md
files: beeone_app/ledger/report/ledger_account_trial_balance/ledger_account_trial_balance.py
tests: beeone_app/tests/ledger/test_buh_144_osva_grouping_columns.py
---

# ОСВ по рахунку — групування за субконто, сальдо й обороти

## Мета
Звіт по рахунку групує за рівнями з `levels` і рахує сальдо та обороти.

## Що зробити
1. Рядки: рівні з `levels` (зовнішній → внутрішній), кожен рівень має підсумок; сортування за поданням значення (рахунки — за кодом).
2. Колонки `group_value`, `opening_dr/cr` (сальдо на `date_from − 1` на найнижчому рівні: > 0 → Дт, < 0 → Кт; на рівнях вище — сума розгорнутих сальдо нижчого рівня, а не згорнуте сальдо групи), `turnover_dr/cr` (`turnover`), `closing_dr/cr` (як на початок на `date_to`); формат 15,2.
3. Групування за субконто «лише обороти» (статті руху грошових коштів на 301) дає лише обороти: сальдо таких рядків порожні, читання із записів (`Group.slow`).
4. Відбори за субконто (`subconto_filters`): значення за типом виду; кілька значень — «або».

## Тести
- [x] `test_group_by_counterparty_contract` — 361: контрагенти А (Д1: Дт 100), Б (Д2: Дт 50, Кт 80) → рівні контрагент → договір, суми за рядками.
- [x] `test_upper_level_expanded_sum` — контрагент з двома договорами: Д1 Дт 100, Д2 Кт 30 → у рядку контрагента `closing_dr = 100`, `closing_cr = 30` (а не згорнуте 70).
- [x] `test_subaccounts_level` — група 36: рівень «Субрахунки» → рядки 361, 362.
- [x] `test_turnover_only_subconto` — 301 за «Статтею руху»: рядки лише з оборотами; `opening_*`, `closing_*` порожні.
- [x] `test_subconto_filter_values` — відбір контрагентів [А] залишає лише А.
- [x] `test_subconto_filter_multiple_values` — [А, Б] — обидва.
- [x] `test_sort_by_presentation` — контрагенти за алфавітом поданням.
- [x] `test_closing_formula_per_row` — кожен рядок: closing = opening + Дт − Кт.
- [x] `test_multi_org` — дві організації — суми додаються.
- [x] `test_default_levels_order` — без `levels` — усі субконто по порядку.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Кількість, валюта, кореспонденція — BUH-145, BUH-146.
