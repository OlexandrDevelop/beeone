---
id: BUH-011
title: Картка рахунку — каркас звіту «Ledger Account Card»: параметри, права
kind: structure
docs: бухоблік/звіт-картка-рахунку.md
sections: Призначення; Параметри і відбори; Права
depends: BUH-052, BUH-002, BUH-006
needs: компанія/організації.md, компанія/валюти.md
files: beeone_app/ledger/report/ledger_account_card/ledger_account_card.py, beeone_app/ledger/report/ledger_account_card/ledger_account_card.js, beeone_app/ledger/report/ledger_account_card/ledger_account_card.json, beeone_app/ledger/platform.py
tests: beeone_app/tests/ledger/test_buh_011_card_structure.py
---

# Картка рахунку — каркас звіту «Ledger Account Card»: параметри, права

## Мета
Є звіт «Картка рахунку» з параметрами й значеннями за замовчуванням.

## Що зробити
1. Звіт `Ledger Account Card` (script report, ref doctype `Ledger Entry`), ролі Бухгалтер, Керівник; `DESK`.
2. Параметри: `date_from`, `date_to` (місяць), `organization` (одна, основна організація користувача; RLS), `account` (обов'язковий; груповий — з субрахунками), `subconto_filters` (таблиця вид→значення; лише види субконто рахунку; застосовується до тієї сторони, де стоїть рахунок), `currency` (лише валютні рахунки), `with_quantity` (так для кількісних), `side` (`debit`/`credit`/«Обидві», за замовчуванням «Обидві»), `corr_account` (з субрахунками), `limit` (5000, обов'язкове).

## Тести
- [x] `test_report_registered` — звіт існує з ролями Бухгалтер, Керівник.
- [x] `test_defaults` — `date_from`/`date_to` поточного місяця, `side = both`, `limit = 5000`.
- [x] `test_account_required` — без `account` → «Не вказано рахунок».
- [x] `test_single_organization` — список організацій у параметрі відхиляється; дозволена одна.
- [x] `test_side_values` — `side` ∈ debit, credit, both.
- [x] `test_access_denied_other_roles` — користувач без ролі — `PermissionError`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Поведінка — BUH-134; обчислення — BUH-135…137.
