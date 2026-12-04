---
id: BUH-007
title: Податки і збори — створення DocType «Tax Kind»
kind: structure
docs: бухоблік/податки-і-збори.md
sections: Призначення; Структура; Поля; Форми; Права
depends: BUH-002, FND-006, FND-007
files: beeone_app/ledger/doctype/tax_kind/tax_kind.json, beeone_app/ledger/doctype/tax_kind/tax_kind.py, beeone_app/ledger/platform.py, beeone_app/tests/factories/ledger.py, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_007_tax_kind_structure.py
---

# Податки і збори — створення DocType «Tax Kind»

## Мета
Є довідник «Податки і збори» (значення субконто `tax_kind` на рахунках 641, 642, 651) з правами, формами й фабрикою.

## Що зробити
1. DocType `Tax Kind` (Ledger, `HiveFirmCatalog`), ім'я запису = `code` (Data 20, обов'язкове, `autoname = "field:code"`), поля: `tax_name` (Data 150, обов'язкове, унікальне), `account` (Link `Ledger Account`, обов'язкове), `budget_code` (Data 8), `is_predefined` (Check, hidden), `deletion_mark` (Check, hidden). `title_field = tax_name`, `search_fields = "code,tax_name"`, ієрархії і власника немає.
2. Форма списку: «Код», «Найменування», «Рахунок обліку», сортування за `tax_name`; форма вибору: «Код», «Найменування».
3. Права: читання — ролі з доступом до обліку; створення і зміна — Бухгалтер, Адміністратор; обмежень на рівні записів немає.
4. `DESK["ledger"]` доповнити `Tax Kind`; фабрика `make_tax_kind(**values)` (рахунок `641` створює `make_ledger_account` з BUH-002).
5. Переклади міток у `uk.csv`.

## Тести
- [x] `test_doctype_fields` — поля `tax_name`, `account`, `budget_code`, `is_predefined`, `deletion_mark`; `account` — Link на `Ledger Account`.
- [x] `test_name_is_code` — запис з `code = "excise"` має `name == "excise"`.
- [x] `test_title_and_search` — `title_field = tax_name`; `search_fields` = `code,tax_name`.
- [x] `test_permissions` — Бухгалтер створює і змінює; користувач без ролі бухобліку створити не може.
- [x] `test_desk_and_factory` — `Tax Kind` у `DESK`; `make_tax_kind()` повертає записаний документ з рахунком 641.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Поведінка полів і перевірки — BUH-022; предвизначені елементи — BUH-023.
