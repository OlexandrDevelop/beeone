---
id: BUH-024
title: План рахунків — поведінка полів «Код» і «Батьківський рахунок», успадкування ознак
kind: behavior
docs: бухоблік/план-рахунків.md
sections: Поведінка полів › Шапка › Код, Найменування, Батьківський рахунок, Вид, Опис; Форми › команда «Створити субрахунок»
depends: BUH-002, FND-004, FND-005
files: beeone_app/ledger/doctype/ledger_account/ledger_account_form.py, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_024_ledger_account_code_parent.py
---

# План рахунків — поведінка полів «Код» і «Батьківський рахунок», успадкування ознак

## Мета
Код, батько, вид і ознаки нового рахунку заповнюються як у 1С: підказка батьківського за кодом, успадкування ознак і субконто від батька.

## Що зробити
1. `on_create`: порожній код; `account_kind` = `active_passive`; якщо форму відкрито командою «Створити субрахунок» на рахунку X — `code = X`, `parent_account = X` (параметр `parent`); якщо відкрито з групи списку — `parent_account` = ця група.
2. `on_copy`: код порожній; найменування, батько, вид, ознаки, ТЧ «Субконто» — з оригіналу; `is_predefined = 0`.
3. `on_change("code")`: якщо `parent_account` порожній і код починається з коду існуючого рахунку — `parent_account` = найдовший такий рахунок.
4. `on_change("parent_account")`: `account_kind`, `off_balance`, `quantity_accounting`, `currency_accounting` і ТЧ «Субконто» беруться з батька; якщо ТЧ вже заповнена — `confirm("Заповнити ознаки і субконто з рахунку {батьківський}?")`.
5. `@choice("Ledger Account", "parent_account")`: не сам рахунок і не його субрахунки; забалансовий лише для забалансового, і навпаки.
6. `account_kind` — при виборі батька дорівнює його виду; `description` — без поведінки.
7. Команда «Створити субрахунок» — whitelisted `new_subaccount_defaults(parent)` повертає значення для `on_create`.

## Тести
- [x] `test_create_subaccount_defaults` — `new("Ledger Account", parent="281")` → код `281`, батько `281`.
- [x] `test_create_from_group_sets_parent` — новий рахунок з контекстом групи `28` → `parent_account = 28`.
- [x] `test_default_kind_active_passive` — нова форма без батька: `account_kind == "active_passive"`.
- [x] `test_copy_clears_code` — копія рахунку 281 має порожній код, ту саму назву, `is_predefined == 0`.
- [x] `test_code_suggests_longest_parent` — код `2811` при існуючих `28` і `281` → `parent_account = 281`.
- [x] `test_code_no_prefix_no_parent` — код `9999` → `parent_account` порожній.
- [x] `test_parent_fills_flags_and_subconto` — батько 281 (К, Номенклатура+Склади) → у нового `quantity_accounting = 1`, `account_kind = active`, ТЧ з `item`, `warehouse`.
- [x] `test_parent_asks_confirmation_if_subconto_filled` — ТЧ вже має рядок → запит «Заповнити ознаки і субконто з рахунку 281?»; з підтвердженням ТЧ замінено.
- [x] `test_parent_choice_excludes_self_and_children` — фільтр вибору батька для рахунку 28 не містить 28, 281, 282, 283.
- [x] `test_parent_choice_off_balance_match` — для балансового рахунку фільтр не містить 02; для забалансового — лише забалансові.
- [x] `test_new_subaccount_defaults_api` — `new_subaccount_defaults("361")` → `{code: "361", parent_account: "361"}`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Серверні перевірки коду і батька — BUH-025; ознаки — BUH-026; ТЧ «Субконто» — BUH-027.
