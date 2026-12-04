---
id: BUH-105
title: Операція (бухгалтерська) — проводки у регістр «Бухгалтерський»
kind: posting
docs: бухоблік/операція-бухгалтерська.md
sections: Рухи по регістрах › Бухгалтерський; Скасування проведення і повторне проведення
depends: BUH-104, BUH-051, BUH-050
needs: компанія/організації.md, компанія/нумерація.md, зарплата/співробітники.md, компанія/користувачі.md, компанія/валюти.md
files: beeone_app/ledger/doctype/ledger_operation/ledger_operation.py
tests: beeone_app/tests/ledger/test_buh_105_ledger_operation_posting.py
---

# Операція (бухгалтерська) — проводки у регістр «Бухгалтерський»

## Мета
Кожен рядок операції стає однією проводкою; скасування й перепроведення працюють.

## Що зробити
1. `make_movements()` повертає `{"Ledger Entry": [...]}`: по одному запису на рядок ТЧ «Проводки» без згортання (виняток із загального правила згортання А1): `organization`, `posting_date`, `posting_time`, `account_dr`, `subconto_dr_1..3` (+ види/типи), `currency_dr`, `account_cr`, `subconto_cr_1..3`, `currency_cr`, `amount`, `qty_dr`, `qty_cr`, `currency_amount_dr`, `currency_amount_cr`, `content` = `content` рядка або `operation_content`, `rule_code = "ОБ"`, `is_manual = 1`; запис через `write_entries` (BUH-051).
2. Контроль залишків немає. Скасування видаляє проводки; повторне проведення і запис проведеного на місці замінюють набір цілком; у закритому періоді — заборона.

## Тести
- [x] `test_two_rows_two_entries` — два рядки → два записи регістру, `rule_code = "ОБ"`, `is_manual = 1`.
- [x] `test_entry_fields_copied` — рядок Дт 301 (каса К1), Кт 401, 1000,00 → запис з цими рахунками, субконто, `amount = 1000`, дата й час документа.
- [x] `test_content_fallback` — порожній `content` рядка → `content` запису = `operation_content`; заповнений — його.
- [x] `test_not_collapsed` — два однакові рядки лишаються двома записами.
- [x] `test_quantity_and_currency_written` — Дт 281, `qty_dr = 5`; Дт 312 USD 100/4100 — записані відповідні кількість і валютна сума.
- [x] `test_off_balance_one_sided` — Дт 024 без Кт → запис з порожнім `account_cr`.
- [x] `test_cancel_removes_entries` — скасування видаляє всі проводки документа.
- [x] `test_repost_replaces` — зміна суми у проведеному документі (редагування на місці) замінює запис, кількість записів не зростає.
- [x] `test_closed_period_blocks_cancel` — скасування в закритому періоді заборонено.
- [x] `test_negative_storno_written` — рядок з сумою -300 записується як -300.
- [x] `test_totals_updated` — `Ledger Totals` оновлено після проведення й після скасування.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Перевірки — BUH-104.
