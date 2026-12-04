---
id: BUH-008
title: Операція (бухгалтерська) — DocType «Ledger Operation» і ТЧ «Проводки»
kind: structure
docs: бухоблік/операція-бухгалтерська.md
sections: Призначення; Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Права
depends: BUH-004, BUH-002, FND-006, FND-007, FND-008
needs: компанія/організації.md, компанія/нумерація.md, зарплата/співробітники.md, компанія/користувачі.md, компанія/валюти.md
files: beeone_app/ledger/doctype/ledger_operation/ledger_operation.json, beeone_app/ledger/doctype/ledger_operation/ledger_operation.py, beeone_app/ledger/doctype/ledger_operation_entry/ledger_operation_entry.json, beeone_app/ledger/platform.py, beeone_app/tests/factories/ledger.py
tests: beeone_app/tests/ledger/test_buh_008_ledger_operation_structure.py
---

# Операція (бухгалтерська) — DocType «Ledger Operation» і ТЧ «Проводки»

## Мета
Є проведений документ «Операція (бухгалтерська)» з табличною частиною проводок, номерами «БО-», правами та редагуванням на місці.

## Що зробити
1. DocType `Ledger Operation` (`HiveFirmDocument`, submittable, `autoname = numbering`): поля `posting_date`, `posting_time` (обов'язкові), `organization` (Link `Organization`, обов'язкове), `operation_content` (Data 250, обов'язкове), `document_amount` (Currency 15,2, read-only), `responsible` (Link `Employee`), `owner` (Link `User`, автоматично), `comment` (Text); ТЧ `entries` типу `Ledger Operation Entry`.
2. Дочірній DocType `Ledger Operation Entry`: `account_dr`, `account_cr` (Link `Ledger Account`), `subconto_dr_1..3`, `subconto_cr_1..3` (Dynamic Link/Data 140), службові `subconto_dr_kind_1..3`, `subconto_dr_doctype_1..3`, `subconto_cr_kind_1..3`, `subconto_cr_doctype_1..3` (приховані), `qty_dr`, `qty_cr` (Float 15,3), `currency_dr`, `currency_cr` (Link `Currency`), `currency_amount_dr`, `currency_amount_cr` (Currency), `amount` (Currency 15,2, обов'язкове), `content` (Data 250).
3. Нумерація (`Numbering Setting`): префікс організації + «БО-» + лічильник, скидання щороку; унікальність у межах організації і року.
4. Права: створення, зміна, проведення — Бухгалтер; перегляд — Бухгалтер, Керівник; редагування проведеного — Бухгалтер у відкритому періоді. `POSTED_EDITABLE` (П17), `DESK["ledger"]`, фабрика `make_ledger_operation(entries=None, **values)` (рядки як словники; організація з ведучим бухобліком і параметрами — через `make_ledger_policy`).

## Тести
- [x] `test_doctype_header_fields` — шапка містить поля з таблиці «Поля шапки» з типами й обов'язковістю.
- [x] `test_entries_child_fields` — ТЧ `entries` містить усі колонки, включно зі службовими видами/типами субконто.
- [x] `test_numbering_prefix` — номер документа організації «Ромашка» має вигляд `<префікс>БО-000001`; наступний — `…000002`.
- [x] `test_numbering_resets_yearly` — документ 2027 року починає лічильник знову.
- [x] `test_submittable_and_posted_editable` — документ submittable і присутній у `POSTED_EDITABLE`.
- [x] `test_permissions_accountant_only` — Бухгалтер створює і проводить; Керівник лише читає.
- [x] `test_factory` — `make_ledger_operation(entries=[{...}])` повертає записаний документ з рядком.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Поведінка полів — BUH-100…103; проведення — BUH-105; друк — BUH-107.
