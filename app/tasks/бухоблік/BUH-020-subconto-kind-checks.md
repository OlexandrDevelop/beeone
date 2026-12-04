---
id: BUH-020
title: Види субконто — поведінка і перевірки полів, заборони
kind: checks
docs: бухоблік/види-субконто.md
sections: Поведінка полів › Шапка; Перевірки при записі
depends: BUH-001, FND-004, FND-005
files: beeone_app/ledger/doctype/subconto_kind/subconto_kind.py, beeone_app/ledger/doctype/subconto_kind/subconto_kind_form.py, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_020_subconto_kind_checks.py
---

# Види субконто — поведінка і перевірки полів, заборони

## Мета
Код, найменування, тип значення і динамічність субконто поводяться як в описі; предвизначені види захищені.

## Що зробити
1. Код: порожній при створенні і копіюванні; після першого запису лише для читання; формат `^[a-z0-9_]+$`; унікальність.
2. Найменування: при копіюванні `<назва> (копія)`; унікальність; редагується навіть у предвизначених.
3. `reference_doctype`: у вибір лише звичайні DocType (не дочірні, не Single) (`@choice`); обов'язкове для не динамічного; лише для читання в предвизначених; при копіюванні з оригіналу.
4. `is_dynamic`: ознака «так» очищує `reference_doctype`, «ні» очищує `allowed_doctypes` (`on_change`); у предвизначених лише для читання.
5. `allowed_doctypes`: кожен рядок (через кому) — існуючий DocType; видимий лише при `is_dynamic` = 1.
6. Зміна `reference_doctype` або `is_dynamic` вже використаного в проводках (є записи `Ledger Entry` з цим видом, перевірка через довідник рахунків і проводки) заборонена.
7. Видалення предвизначеного заборонене.

## Тести
- [x] `test_code_format_rejected` — код `Counter-Party` → «Код може містити лише латинські малі літери, цифри і _».
- [x] `test_code_unique` — другий вид з кодом `counterparty` → «Вид субконто «counterparty» уже існує».
- [x] `test_code_readonly_after_save` — зміна коду збереженого запису відхиляється.
- [x] `test_name_unique` — друге найменування «Контрагенти» → «Вид субконто «Контрагенти» уже існує».
- [x] `test_copy_name_suffix` — копія виду «Проєкти» має найменування «Проєкти (копія)» і порожній код.
- [x] `test_reference_required_when_not_dynamic` — не динамічний без типу → «Не вказано тип значення субконто».
- [x] `test_reference_choice_excludes_child_and_single` — `@choice` не пропускає дочірній DocType і Single; пропускає `Counterparty`.
- [x] `test_is_dynamic_on_clears_reference` — `change(doc, "is_dynamic", 1)` → `reference_doctype` порожній.
- [x] `test_is_dynamic_off_clears_allowed` — `change(doc, "is_dynamic", 0)` → `allowed_doctypes` порожній.
- [x] `test_allowed_doctypes_unknown` — `allowed_doctypes = "Cash Box, Nonexistent"` → «DocType «Nonexistent» не існує».
- [x] `test_type_change_blocked_when_used` — вид `item` використано в проводці; зміна `reference_doctype` → «Вид субконто «Номенклатура» уже використовується в проводках; тип значення змінити не можна»; те саме для `is_dynamic`.
- [x] `test_predefined_cannot_be_deleted` — видалення предвизначеного `counterparty` → «Предвизначений вид субконто «Контрагенти» не можна видалити».
- [x] `test_predefined_fields_readonly` — у предвизначеному `reference_doctype` і `is_dynamic` лише для читання; `kind_name` редагується.
- [x] `test_delete_blocked_when_in_account` — вид у ТЧ «Субконто» рахунку — видалення відхиляє перевірка посилань платформи.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Створення DocType — BUH-001; перевірка DocType значення при проведенні (текст «Документ «{д}» не може бути субконто «{вид}»») — BUH-205.
