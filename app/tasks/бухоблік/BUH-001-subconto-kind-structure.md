---
id: BUH-001
title: Види субконто — створення DocType «Subconto Kind»
kind: structure
docs: бухоблік/види-субконто.md
sections: Призначення; Структура; Поля; Форми; Права
depends: FND-006, FND-007, FND-003
files: beeone_app/ledger/doctype/subconto_kind/subconto_kind.json, beeone_app/ledger/doctype/subconto_kind/subconto_kind.py, beeone_app/ledger/platform.py, beeone_app/tests/factories/ledger.py, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_001_subconto_kind_structure.py
---

# Види субконто — створення DocType «Subconto Kind»

## Мета
Є DocType `Subconto Kind` (план видів характеристик субконто бухобліку) зі всіма полями, правами й фабрикою для тестів; на нього посилаються рахунки, проводки і колонки регістру.

## Що зробити
1. DocType `Subconto Kind` (модуль Ledger, не submittable; ім'я запису = код, вводиться користувачем: `autoname = "prompt"`): поля `kind_name` (Data 100, обов'язкове, унікальне), `reference_doctype` (Link на DocType; обов'язкове лише коли `is_dynamic` = 0), `is_dynamic` (Check, 0), `allowed_doctypes` (Small Text; обов'язкове лише коли `is_dynamic` = 1), `is_predefined` (Check, hidden), `deletion_mark` (Check, hidden).
2. Ім'я запису (`name`) = код, Data(40), `title_field = kind_name`, пошук за кодом і найменуванням (`search_fields = "name,kind_name"`). Ієрархії і власника немає.
3. Клас `SubcontoKind(HiveFirmCatalog)`; предвизначеність — через `is_predefined` (заборона зміни `reference_doctype`, `is_dynamic` і видалення — задача BUH-020).
4. Форма списку: колонки «Код», «Найменування», «Тип значення», «Динамічний»; сортування за `kind_name`. Форма вибору: «Найменування», «Тип значення».
5. Права: читання — ролі з доступом до бухобліку (Accounts User, Бухгалтер, Адміністратор); створення, зміна — Бухгалтер, Адміністратор; видалення — Адміністратор.
6. `platform.py` модуля `ledger`: `DESK = {"ledger": ["Subconto Kind"]}`. Фабрика `make_subconto_kind(**values)` у `beeone_app/tests/factories/ledger.py` (унікальний код через `make_tag()`).
7. Переклади назв DocType, міток полів у `uk.csv`.

## Тести
- [x] `test_doctype_fields` — DocType має поля `kind_name`, `reference_doctype`, `is_dynamic`, `allowed_doctypes`, `is_predefined`, `deletion_mark` з типами з опису.
- [x] `test_reference_doctype_mandatory_when_not_dynamic` — `is_dynamic` = 0 — `reference_doctype` обов'язкове; `is_dynamic` = 1 — обов'язкове `allowed_doctypes`.
- [x] `test_title_and_search_fields` — `title_field = kind_name`; `search_fields` містить `name` і `kind_name`.
- [x] `test_roles_permissions` — Бухгалтер створює і змінює, користувач без ролі бухобліку не читає; видалення тільки Адміністратор.
- [x] `test_desk_entry` — `Subconto Kind` є в `DESK` модуля `ledger`.
- [x] `test_factory_creates_unique` — `make_subconto_kind()` двічі підряд створює два записи з різними кодами.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Перевірки полів — BUH-020; предвизначені 15 видів — BUH-021.
