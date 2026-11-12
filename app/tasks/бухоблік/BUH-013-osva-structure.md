---
id: BUH-013
title: ОСВ по рахунку — каркас звіту «Ledger Account Trial Balance»: параметри, права
kind: structure
docs: бухоблік/звіт-осв-по-рахунку.md
sections: Призначення; Параметри і відбори; Права
depends: BUH-052, BUH-002, BUH-001
needs: компанія/організації.md
files: hivefirm/ledger/report/ledger_account_trial_balance/ledger_account_trial_balance.py, hivefirm/ledger/report/ledger_account_trial_balance/ledger_account_trial_balance.js, hivefirm/ledger/report/ledger_account_trial_balance/ledger_account_trial_balance.json, hivefirm/ledger/platform.py
tests: hivefirm/tests/ledger/test_buh_013_osva_structure.py
---

# ОСВ по рахунку — каркас звіту «Ledger Account Trial Balance»: параметри, права

## Мета
Є звіт «ОСВ по рахунку» з параметрами.

## Що зробити
1. Звіт `Ledger Account Trial Balance` (script report), ролі Бухгалтер, Керівник; `DESK`.
2. Параметри: `date_from`, `date_to` (місяць), `organizations` (як в ОСВ), `account` (обов'язковий, будь-який, у т. ч. груповий — з усіма субрахунками), `levels` (список: види субконто рахунку, «Субрахунки», «Валюта»; за замовчуванням усі субконто по порядку), `subconto_filters` (таблиця вид → список значень), `currency` (лише валютні рахунки), `with_quantity` (так для кількісних), `by_corr` (ні).

## Тести
- [ ] `test_report_registered` — звіт існує, ролі Бухгалтер, Керівник.
- [ ] `test_defaults` — дати поточного місяця; `by_corr = 0`.
- [ ] `test_account_required` — без рахунку → «Не вказано рахунок».
- [ ] `test_group_account_allowed` — `account = 36` дозволено.
- [ ] `test_access_denied` — користувач без ролі — `PermissionError`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `hivefirm/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
