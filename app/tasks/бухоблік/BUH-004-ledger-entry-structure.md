---
id: BUH-004
title: Регістр «Бухгалтерський» — DocType «Ledger Entry» (запис регістру бухгалтерії) і індекси
kind: structure
docs: бухоблік/регістр-бухгалтерський.md
sections: Призначення; Структура (записи); Підсумки та продуктивність (індекси)
depends: BUH-002, BUH-001, FND-006, FND-007
needs: компанія/організації.md, компанія/валюти.md
files: beeone_app/ledger/doctype/ledger_entry/ledger_entry.json, beeone_app/ledger/doctype/ledger_entry/ledger_entry.py, beeone_app/ledger/chart.py, beeone_app/ledger/platform.py, beeone_app/tests/factories/ledger.py
tests: beeone_app/tests/ledger/test_buh_004_ledger_entry_structure.py
---

# Регістр «Бухгалтерський» — DocType «Ledger Entry» (запис регістру бухгалтерії) і індекси

## Мета
Є регістр бухгалтерії `Ledger Entry` вида `Accounting` з усіма полями проводки, прив'язаний до плану рахунків, у який пишуть лише проведення документів.

## Що зробити
1. DocType `Ledger Entry` (запис `Register`, `register_kind = Accounting`, `registrar_type_field = registrar_type`, `registrar_field = registrar`, `line_no_field = line_no`, `date_field = posting_date`, `time_field = posting_time`, `totals = "Monthly turnovers"`; `totals_doctype = "Ledger Totals"` проставляє BUH-050). Прямий запис заборонено (`check_direct_write`).
2. Системні поля: `registrar_type` (Link DocType), `registrar` (Dynamic Link, обов'язкове), `line_no` (Int 6), `posting_date` (Date, обов'язкове), `posting_time` (Time).
3. Виміри: `organization` (Link `Organization`, `restrict_rows`), `account_dr`, `account_cr` (Link `Ledger Account`, порожній лише для однобічної забалансової проводки), `subconto_dr_1..3`, `subconto_cr_1..3` (Data 140 — значення динамічного субконто), `currency_dr`, `currency_cr` (Link `Currency`).
4. Реквізити: `subconto_dr_kind_1..3`, `subconto_cr_kind_1..3` (Link `Subconto Kind`), `subconto_dr_doctype_1..3`, `subconto_cr_doctype_1..3` (Link DocType), `content` (Data 250), `rule_code` (Data 40), `is_manual` (Check).
5. Ресурси: `amount` (Currency 15,2), `qty_dr`, `qty_cr` (Float 15,3), `currency_amount_dr`, `currency_amount_cr` (Currency 15,2). Дочірніх таблиць немає.
6. Індекси: (`organization`, `posting_date`), (`account_dr`, `posting_date`), (`account_cr`, `posting_date`), (`registrar_type`, `registrar`).
7. `chart.ensure_chart_of_accounts()` (BUH-002) пов'язує регістр із планом: `Register.chart = Ledger Account`. Права: читання — ролі бухобліку; запис лише через проведення (ні для кого напряму).
8. `has_entries(account)` з BUH-025 тепер перевіряє `Ledger Entry` (Дт або Кт). Фабрика `make_ledger_entry` у `factories/ledger.py` пише проводку через `RecordSet` фіктивного реєстратора `Ledger Operation` (тестовий).

## Тести
- [x] `test_register_kind_accounting` — запис `Register` для `Ledger Entry`: вид `Accounting`, `totals = Monthly turnovers`, поля реєстратора/дати за описом.
- [x] `test_all_subconto_fields` — існують 3×(значення, вид, тип) для Дт і Кт: `subconto_dr_1`, `subconto_dr_kind_1`, `subconto_dr_doctype_1` … `subconto_cr_3`, `subconto_cr_doctype_3`.
- [x] `test_resource_fields` — `amount`, `qty_dr`, `qty_cr`, `currency_amount_dr`, `currency_amount_cr` мають тип з описа.
- [x] `test_indexes_exist` — у БД є чотири індекси з описа.
- [x] `test_direct_insert_forbidden` — `frappe.get_doc({"doctype": "Ledger Entry", ...}).insert()` поза проведенням → помилка `check_direct_write`.
- [x] `test_organization_restrict_rows` — користувач з обмеженням на організацію А не читає проводки організації Б.
- [x] `test_has_entries_sees_entries` — `has_entries("361")` після запису проводки Дт 361 → True; для 362 → False.
- [x] `test_registrar_required` — запис без реєстратора відхиляється платформою.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Підсумки `Ledger Totals` — BUH-050; перевірки проводки — BUH-051; читання — BUH-052.
