---
id: BUH-003
title: Рахунки обліку — регістр відомостей «Ledger Account Mapping»
kind: structure
docs: бухоблік/рахунки-обліку.md
sections: Призначення; Структура; Хто пише; Контроль; Підсумки та продуктивність
depends: BUH-002, BUH-006, FND-006, FND-007
needs: компанія/організації.md, компанія/структурні-одиниці.md, номенклатура/номенклатура.md, номенклатура/категорії-номенклатури.md, контрагенти/контрагенти.md, контрагенти/договори-контрагентів.md, фінанси/статті-доходів-і-витрат.md, зарплата/види-нарахувань-і-утримань.md
files: beeone_app/ledger/doctype/ledger_account_mapping/ledger_account_mapping.json, beeone_app/ledger/doctype/ledger_account_mapping/ledger_account_mapping.py, beeone_app/ledger/platform.py, beeone_app/tests/factories/ledger.py
tests: beeone_app/tests/ledger/test_buh_003_account_mapping_structure.py
---

# Рахунки обліку — регістр відомостей «Ledger Account Mapping»

## Мета
Є неперіодичний незалежний регістр відомостей «Рахунки обліку» (призначення, організація, об'єкт, склад → рахунок), з унікальним ключем і правами.

## Що зробити
1. Регістр `Ledger Account Mapping` (`Register`, вид `Information: Plain`, без реєстратора). Виміри: `account_purpose` (Select `ACCOUNT_PURPOSE`, обов'язковий, без RLS), `organization` (Link `Organization`, порожня = усі, RLS за організаціями), `object_type` (Link DocType) + `object` (Dynamic Link за `object_type`; складений вимір: Item, Item Category, Counterparty, Counterparty Contract, Income Expense Item, Business Unit, Earning Deduction Kind; порожній = за замовчуванням), `warehouse` (Link `Business Unit`). Ресурси: `account` (Link `Ledger Account`, обов'язковий), `currency_account` (Link `Ledger Account`), `expense_element` (Select `EXPENSE_ELEMENT`).
2. Ключ (`account_purpose`, `organization`, `object_type`, `object`, `warehouse`) унікальний (унікальний індекс з coalesce порожніх у ''), індекс (`account_purpose`, `object`, `organization`, `warehouse`). Підсумків і контролю від'ємних значень немає.
3. Права: читання — ролі бухобліку; запис — Бухгалтер, Адміністратор. `DESK["ledger"]` доповнити `Ledger Account Mapping`; фабрика `make_ledger_account_mapping(**values)`.

## Тести
- [x] `test_register_kind_plain` — регістр має вид `Information: Plain`, без реєстратора.
- [x] `test_dimensions_and_resources` — виміри `account_purpose`, `organization`, `object_type`, `object`, `warehouse`; ресурси `account`, `currency_account`, `expense_element`.
- [x] `test_dynamic_object_link` — `object` — Dynamic Link за `object_type`; збереження запису з `object_type = Item` і існуючою номенклатурою проходить.
- [x] `test_unique_key_in_db` — два записи з однаковим ключем (порожні організація, об'єкт, склад) відхиляються унікальним індексом.
- [x] `test_same_purpose_different_org_allowed` — той самий `account_purpose` з різними організаціями — два записи дозволені.
- [x] `test_rls_organization` — користувач з обмеженням на організацію бачить записи своєї організації і записи «для всіх».
- [x] `test_permissions` — запис — лише Бухгалтер, Адміністратор.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Поведінка полів і перевірки — BUH-043, BUH-044; значення за замовчуванням і пошук А2 — BUH-045, BUH-046; список — BUH-047.
