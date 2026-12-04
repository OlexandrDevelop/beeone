---
id: BUH-139
title: ОСВ — рахунки, сальдо на початок, обороти, сальдо на кінець
kind: report
docs: бухоблік/звіт-осв.md
sections: Групування; Колонки (показники); Підсумок «Разом»
depends: BUH-012
needs: компанія/організації.md
files: beeone_app/ledger/report/ledger_trial_balance/ledger_trial_balance.py
tests: beeone_app/tests/ledger/test_buh_139_osv_core_columns.py
---

# ОСВ — рахунки, сальдо на початок, обороти, сальдо на кінець

## Мета
ОСВ показує для кожного рахунку шість сум і підсумок «Разом» по балансових рахунках.

## Що зробити
1. Рядки: рахунок першого рівня → субрахунки (дерево за `parent_account`, якщо деталізація «Рахунки і субрахунки»); сортування за кодом як рядком. Деталізація «Рахунки» — лише рахунки першого рівня (суми субрахунків згорнуто).
2. Колонки: `account` («код найменування», відступ за рівнем), `opening_dr`/`opening_cr` (`acc_balance` на `date_from − 1`: сальдо > 0 → Дт, < 0 → Кт модуль), `turnover_dr`/`turnover_cr` (`acc_turnover` за період), `closing_dr`/`closing_cr` (як на початок, на `date_to`). Підсумок у групах — сума; формат 15,2.
3. Рядок «Разом» — по балансових рахунках (суми лише рахунків першого рівня, без подвоєння субрахунків).
4. Відбір `accounts` (з субрахунками); `hide_empty` — рядки, де всі шість сум = 0, не показуються; кілька організацій — зведена відомість (суми додаються).

## Тести
- [x] `test_opening_turnover_closing` — до періоду Дт 301 1000; у періоді Дт 301 500, Кт 301 200 → opening_dr 1000, turnover 500/200, closing_dr 1300.
- [x] `test_opening_credit_column` — сальдо на початок -300 → `opening_cr = 300`, `opening_dr = 0`.
- [x] `test_account_tree_levels` — рахунок 28 → 281, 282 з відступами; рахунок 28 містить суму субрахунків.
- [x] `test_detail_level_accounts` — «Рахунки» — лише `28`, без 281/282, суми згорнуто.
- [x] `test_sort_by_code_string` — порядок 10, 103, 104, 11, 20, 201.
- [x] `test_total_row_balanced` — Σ opening_dr = Σ opening_cr, Σ turnover_dr = Σ turnover_cr, Σ closing_dr = Σ closing_cr на наборі з трьох проводок.
- [x] `test_total_not_double_counting` — «Разом» = сума рахунків першого рівня, не першого + субрахунків.
- [x] `test_hide_empty_true` — рахунок з усіма нулями не виводиться; `hide_empty = 0` — виводиться.
- [x] `test_accounts_filter_with_sub` — відбір `36` → 361 і 362 (з групою).
- [x] `test_multi_org_summed` — дві організації: суми додаються.
- [x] `test_other_org_excluded` — організація поза відбором не входить.
- [x] `test_closing_formula_per_account` — для кожного рахунку closing = opening + turnover_dr − turnover_cr зі знаком (перевірка у тесті на 5 рахунках).

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Розгорнуте сальдо, забалансові, валюта, кількість — BUH-140, BUH-141.
