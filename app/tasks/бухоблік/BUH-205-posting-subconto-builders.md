---
id: BUH-205
title: Правила проводок — побудова субконто, динамічні типи та перевірка DocType значення
kind: posting
docs: бухоблік/проводки-документів.md
sections: Позначення в таблиці (субконто); Кроки алгоритму; види-субконто › Допустимі типи (перевірка при проведенні)
depends: BUH-016, BUH-021, BUH-020
needs: контрагенти/контрагенти.md
files: beeone_app/ledger/postings/subconto.py
tests: beeone_app/tests/ledger/test_buh_205_posting_subconto_builders.py
---

# Правила проводок — побудова субконто, динамічні типи та перевірка DocType значення

## Мета
Правила будують субконто за скороченнями (К, Д, ДР, Н, НГ, С, П, Кс, БР, СРГК, СДВ, Пр, НА, ПЗ); динамічні субконто несуть пару (DocType, значення).

## Що зробити
1. `subconto.build(account, **values)` повертає до трьох субконто в порядку ТЧ «Субконто» рахунку: К = `counterparty`, Д = `contract`, ДР = `settlement_document` (динамічне), Н = `item`, НГ = `item_category` (категорія номенклатури), С = `warehouse`, П = `department`, Кс = `cash_box` (динамічне: `Cash Box` або `POS Register`), БР = `bank_account`, СРГК = `cash_flow_item`, СДВ = `income_expense_item`, Пр = `employee`, НА = `fixed_asset`, ПЗ = `tax_kind`. Порожнє значення для виду, якого немає в правилі, допускається; для виду «Статті руху грошових коштів» на 301/311 — «лише обороти».
2. Для динамічного виду — пара (DocType, значення); перевірка: DocType значення має бути в `allowed_doctypes` виду: «Документ «{д}» не може бути субконто «{вид}»».
3. Нормалізація порядку: значення розкладаються у `subconto_dr_1..3` + `…_kind_n` + `…_doctype_n` за рахунком (BUH-051). Субконто, якого на рахунку немає, відкидається з помилкою платформи «субконто не визначене на рахунку».

## Тести
- [x] `test_order_follows_account` — для 361 субконто (К, Д, ДР) → слоти 1, 2, 3 у цьому порядку незалежно від порядку аргументів.
- [x] `test_item_and_warehouse` — 281 → (Н, С).
- [x] `test_cash_box_dynamic_pair` — 301 з касою РРО → тип `POS Register`, значення назва; з касою організації → `Cash Box`.
- [x] `test_settlement_document_dynamic_pair` — ДР = «Видаткова накладна ТД-1» → тип `Sales Shipment`.
- [x] `test_dynamic_type_not_allowed` — ДР = документ типу `Event` → «Документ «Event» не може бути субконто «Документи розрахунків з контрагентами»».
- [x] `test_cash_box_type_not_allowed` — `cash_box` = `Bank Account` → «Документ «Bank Account» не може бути субконто «Каси»».
- [x] `test_turnover_only_cash_flow_item` — 301: СРГК передається; вид позначений «лише обороти» → у підсумках порожній (перевірка через `Ledger Totals`).
- [x] `test_undefined_subconto_rejected` — передано `item` для рахунку 361 → помилка «субконто не визначене на рахунку» у форматі повідомлення BUH-016.
- [x] `test_empty_value_allowed` — рахунок 361 без договору — слот 2 порожній, проводка записана.
- [x] `test_tax_kind_and_employee` — 641 → (ПЗ), 661 → (Пр), 131 → (НА).
- [x] `test_nomenclature_group_for_revenue` — 702 → (НГ) категорія номенклатури рядка.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
