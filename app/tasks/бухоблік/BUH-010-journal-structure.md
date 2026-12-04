---
id: BUH-010
title: Журнал проводок — каркас звіту «Ledger Journal»: параметри, права
kind: structure
docs: бухоблік/звіт-журнал-проводок.md
sections: Призначення; Параметри і відбори; Права
depends: BUH-052, BUH-004
needs: компанія/організації.md
files: beeone_app/ledger/report/ledger_journal/ledger_journal.py, beeone_app/ledger/report/ledger_journal/ledger_journal.js, beeone_app/ledger/report/ledger_journal/ledger_journal.json, beeone_app/ledger/platform.py, beeone_app/tests/factories/ledger.py
tests: beeone_app/tests/ledger/test_buh_010_journal_structure.py
---

# Журнал проводок — каркас звіту «Ledger Journal»: параметри, права

## Мета
Є звіт «Журнал проводок» на `report_engine` з усіма параметрами, значеннями за замовчуванням і обмеженнями.

## Що зробити
1. Звіт `Ledger Journal` (script report, модуль Ledger, ref doctype `Ledger Entry`), ролі: Бухгалтер, Керівник (читання); `DESK["ledger"]`.
2. Параметри (ідентифікатор → тип → за замовчуванням → обов'язковий): `date_from` (перше число поточного місяця, так), `date_to` (останній день поточного місяця, так), `organizations` (список Organization; основна організація користувача; так; лише організації з бухобліком і доступні за RLS), `account_dr`, `account_cr` (списки рахунків, з субрахунками), `registrar` (динамічне посилання на документ; заповнений — період ігнорується), `registrar_type` (список DocType, лише ті, що мають проводки), `rule_code` (рядок), `manual_only` (Check, ні), `subconto_value` (динамічне посилання), `limit` (число, 5000, обов'язкове).
3. Функція `defaults()` повертає значення за замовчуванням на поточну дату; `validate_filters(filters)` перевіряє `date_from ≤ date_to`.
4. Тести викликають `execute(filters)` модуля звіту, що повертає `(columns, data)`.

## Тести
- [x] `test_report_registered` — звіт `Ledger Journal` існує, ref doctype `Ledger Entry`, ролі Бухгалтер, Керівник.
- [x] `test_defaults_dates` — `on_date("2026-03-15")`: `date_from = 2026-03-01`, `date_to = 2026-03-31`, `limit = 5000`.
- [x] `test_defaults_org` — `organizations` = основна організація користувача.
- [x] `test_date_order_validated` — `date_from > date_to` → помилка перевірки періоду.
- [x] `test_organizations_choice` — організація без бухобліку не пропонується; організація поза RLS користувача — також.
- [x] `test_registrar_type_choice` — `registrar_type` пропонує лише DocType, що мають проводки (у тесті — `Ledger Operation`).
- [x] `test_access_denied_for_other_roles` — користувач без ролей бухобліку отримує `PermissionError`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Обчислення — BUH-130, BUH-131; поведінка параметрів — BUH-132.
