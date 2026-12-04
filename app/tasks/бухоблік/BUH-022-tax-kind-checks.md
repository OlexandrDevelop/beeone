---
id: BUH-022
title: Податки і збори — поведінка полів і перевірки
kind: checks
docs: бухоблік/податки-і-збори.md
sections: Поведінка полів › Шапка; Перевірки при записі
depends: BUH-007, FND-004, FND-005
files: beeone_app/ledger/doctype/tax_kind/tax_kind.py, beeone_app/ledger/doctype/tax_kind/tax_kind_form.py, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_022_tax_kind_checks.py
---

# Податки і збори — поведінка полів і перевірки

## Мета
Код, найменування, рахунок і КБК податку заповнюються й перевіряються як в описі.

## Що зробити
1. `on_create`: `account` = рахунок 641; код і найменування порожні. `on_copy`: код порожній; `tax_name` = `<назва> (копія)`; `account`, `budget_code` з оригіналу; `is_predefined` = 0.
2. `code`: формат `^[a-z0-9_]+$` і унікальність; лише для читання в предвизначених.
3. `tax_name`: унікальне.
4. `account` (`@choice`): рахунки 641, 642, 651 та їхні субрахунки, не групові; лише для читання в предвизначених; серверна перевірка наявності субконто `tax_kind` на рахунку (за ТЧ «Субконто» рахунку).
5. `budget_code`: якщо заповнений — 8 цифр.
6. Видалення предвизначеного заборонене (`predefined_field`).

## Тести
- [x] `test_defaults_account_641` — `new("Tax Kind")` → `account` = рахунок 641.
- [x] `test_copy_clears_code` — копія податку «Єдиний податок» має порожній код і найменування «Єдиний податок (копія)».
- [x] `test_code_unique` — другий податок з кодом `vat` → «Податок з кодом «vat» уже існує».
- [x] `test_code_format` — код `VAT-1` → «Код може містити лише латинські малі літери, цифри і _».
- [x] `test_name_unique` — друге найменування «Військовий збір» → «Податок «Військовий збір» уже існує».
- [x] `test_account_choice_allows_641_642_651` — фільтр вибору пропускає 641, 642, 651 і відхиляє 311.
- [x] `test_account_group_rejected` — груповий рахунок 64 не вибирається.
- [x] `test_account_without_subconto_rejected` — рахунок 631 (без субконто «Податки і збори») → «На рахунку 631 немає субконто «Податки і збори»».
- [x] `test_budget_code_8_digits` — `budget_code = "1401010"` → «Код бюджетної класифікації має складатися з 8 цифр»; `"14010100"` приймається.
- [x] `test_predefined_code_account_readonly` — у предвизначеного `vat` `code` і `account` лише для читання, `tax_name` редагується.
- [x] `test_predefined_delete_blocked` — видалення `vat` → «Предвизначений елемент «Податок на додану вартість» не можна видалити».

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
DocType — BUH-007; 6 предвизначених елементів — BUH-023.
