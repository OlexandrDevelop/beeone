---
id: BUH-120
title: Закриття періоду — форма списку, форма документа, команди
kind: list
docs: бухоблік/закриття-періоду.md
sections: Форми; Права
depends: BUH-009, BUH-118
needs: компанія/організації.md
files: beeone_app/ledger/doctype/ledger_period_closing/ledger_period_closing_list.js, beeone_app/ledger/doctype/ledger_period_closing/ledger_period_closing.js, beeone_app/ledger/doctype/ledger_period_closing/ledger_period_closing_list.py
tests: beeone_app/tests/ledger/test_buh_120_period_closing_list.py
---

# Закриття періоду — форма списку, форма документа, команди

## Мета
Список закриттів з відборами й кольорами, форма з командами.

## Що зробити
1. Колонки списку: «Місяць», «Організація», «Стан», «Номер», «Відповідальний»; відбори за організацією, роком; колір за станом.
2. Форма документа: шапка, ТЧ «Кроки», команди «Виконати закриття», «Виконати з кроку…», «Скасувати закриття», «Журнал проводок» (відкриває `Ledger Journal` з відбором за документом), «ОСВ за місяць» (відкриває `Ledger Trial Balance` з періодом і організацією) — сервер `command_context(doc)` повертає параметри відкриття звітів.

## Тести
- [x] `test_list_columns` — метадані списку: Місяць, Організація, Стан, Номер, Відповідальний.
- [x] `test_year_filter` — відбір за роком 2026 не повертає закриття 2025.
- [x] `test_row_color` — рядок зі станом `error` має червоний індикатор.
- [x] `test_commands_present` — у формі є 5 команд.
- [x] `test_journal_context` — `command_context(doc)["journal"]` = {registrar: doc.name}.
- [x] `test_trial_balance_context` — `command_context(doc)["trial_balance"]` = {organization, from: 2026-03-01, to: 2026-03-31}.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
