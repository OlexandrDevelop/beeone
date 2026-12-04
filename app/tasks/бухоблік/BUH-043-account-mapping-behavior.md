---
id: BUH-043
title: Рахунки обліку — поведінка полів форми запису
kind: behavior
docs: бухоблік/рахунки-обліку.md
sections: Форма запису › Призначення, Організація, Об'єкт обліку, Склад, Рахунок у валюті, Елемент витрат
depends: BUH-003, FND-004, FND-005
needs: компанія/організації.md, компанія/структурні-одиниці.md, номенклатура/номенклатура.md, номенклатура/категорії-номенклатури.md, контрагенти/контрагенти.md, контрагенти/договори-контрагентів.md, фінанси/статті-доходів-і-витрат.md, зарплата/види-нарахувань-і-утримань.md
files: beeone_app/ledger/doctype/ledger_account_mapping/ledger_account_mapping_form.py, beeone_app/ledger/doctype/ledger_account_mapping/ledger_account_mapping.js, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_043_account_mapping_behavior.py
---

# Рахунки обліку — поведінка полів форми запису

## Мета
Форма запису «Рахунок обліку» поводиться за описом: що очищується при зміні призначення, які значення підставляються, що видиме.

## Що зробити
1. `on_create`: `account_purpose` з відбору списку, інакше `stock`; `organization` порожня; `object` — об'єкт, з картки якого відкрито форму (номенклатура, категорія, контрагент, договір, стаття); `expense_element = other` (лише для `income_expense`).
2. `on_copy`: усі поля з оригіналу.
3. `on_change("account_purpose")`: очищує `object`, якщо тип не допустимий для нового призначення; `warehouse` — для призначень, крім `stock` і `consigned_stock`; `currency_account` — крім `settlements`/`advances`; `expense_element` — крім `income_expense`; `account` — якщо не проходить обмеження вибору нового призначення.
4. `on_change("organization")`: `warehouse` очищується, якщо склад не належить новій організації (поле «Організація» структурної одиниці).
5. `on_change("account")` для `settlements`: `currency_account` = валютний відповідник (361→362, 631→632), якщо існує; інакше порожній.
6. Видимість: `organization` — лише коли в базі більше однієї організації; `warehouse` — лише для `stock`, `consigned_stock`; `currency_account` — лише для `settlements`, `advances` і коли увімкнено облік у валютах; `expense_element` — лише для `income_expense`; заголовок колонки `object` за призначенням: «Номенклатура / категорія», «Контрагент / договір», «Стаття», «Підрозділ / вид нарахування».
7. `@choice` для `object` — допустимі типи за призначенням (див. BUH-044), без позначених на видалення; для `warehouse` — Business Unit типу «Склад» або «Роздрібний магазин»; для `organization` — доступні користувачу.

## Тести
- [x] `test_default_purpose_stock` — `new("Ledger Account Mapping")` → `account_purpose = "stock"`.
- [x] `test_default_purpose_from_filter` — відбір списку `account_purpose = revenue` → нова форма з `revenue`.
- [x] `test_object_from_item_card` — відкриття з картки номенклатури X → `object_type = Item`, `object = X`.
- [x] `test_purpose_change_clears_incompatible_object` — `stock` + номенклатура → зміна на `settlements` очищує `object`.
- [x] `test_purpose_change_keeps_compatible_object` — `revenue` → `cost_of_sales` лишає номенклатуру.
- [x] `test_purpose_change_clears_warehouse` — `stock` зі складом → `settlements` очищує `warehouse`.
- [x] `test_purpose_change_clears_account` — рахунок 281 при зміні на `settlements` очищується.
- [x] `test_purpose_change_clears_expense_element` — `income_expense` з `materials` → `stock`: `expense_element` порожній.
- [x] `test_org_change_clears_foreign_warehouse` — склад організації А, нова організація Б → `warehouse` порожній.
- [x] `test_currency_account_default_361_362` — `settlements` + account 361 → `currency_account = 362`; 631 → 632; 377 → порожній.
- [x] `test_expense_element_default_other` — `income_expense` → `expense_element = other`.
- [x] `test_warehouse_choice_types` — фільтр складів: лише «Склад» і «Роздрібний магазин».
- [x] `test_visibility_by_purpose` — метадані: `warehouse` видимий для `stock`, прихований для `revenue`; `expense_element` видимий лише для `income_expense`.
- [x] `test_object_column_title` — заголовок для `settlements` — «Контрагент / договір»; для `payroll_expense` — «Підрозділ / вид нарахування».

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Серверні перевірки — BUH-044.
