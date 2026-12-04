---
id: BUH-146
title: ОСВ по рахунку — кореспонденція (by_corr)
kind: report
docs: бухоблік/звіт-осв-по-рахунку.md
sections: Колонки (Кор. рахунок); Параметри (Кореспонденція)
depends: BUH-144
needs: компанія/організації.md
files: beeone_app/ledger/report/ledger_account_trial_balance/ledger_account_trial_balance.py
tests: beeone_app/tests/ledger/test_buh_146_osva_correspondence.py
---

# ОСВ по рахунку — кореспонденція (by_corr)

## Мета
Під групою можна показати обороти в кореспонденції з іншими рахунками.

## Що зробити
1. `by_corr = так`: під рядком групи — рядки кореспонденції: колонка `corr_account` (код і назва), обороти Дт/Кт за `corr_turnover` (читання із записів); для рахунку Дт — кор. рахунки Кт, для Кт — Дт.
2. Рядок кореспонденції розшифровується в `Ledger Journal` з відбором Дт/Кт.

## Тести
- [x] `test_corr_rows_for_361` — 361: Дт 361 Кт 702 (500), Дт 311 Кт 361 (200) → під групою рядки: 702 → Дт 500; 311 → Кт 200.
- [x] `test_corr_sums_equal_turnover` — Σ кореспонденцій по Дт = `turnover_dr` групи.
- [x] `test_corr_hidden_by_default` — без прапорця рядків немає.
- [x] `test_drill_to_journal` — розшифровка рядка 361/702 повертає фільтри журналу `account_dr=361`, `account_cr=702`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
