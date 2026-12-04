---
id: BUH-046
title: Рахунки обліку — пошук рахунку А2: ланцюжок ключів, батьківські об'єкти, валютний рахунок
kind: posting
docs: бухоблік/рахунки-обліку.md
sections: Типові запити (А2); Структура › Ресурс «Рахунок у валюті»
depends: BUH-003, BUH-045, BUH-044
needs: номенклатура/номенклатура.md, номенклатура/категорії-номенклатури.md, контрагенти/договори-контрагентів.md, компанія/структурні-одиниці.md, фінанси/статті-доходів-і-витрат.md
files: beeone_app/ledger/resolver.py
tests: beeone_app/tests/ledger/test_buh_046_account_resolver_a2.py
---

# Рахунки обліку — пошук рахунку А2: ланцюжок ключів, батьківські об'єкти, валютний рахунок

## Мета
Функція `account_for(...)` повертає рахунок обліку за регістром «Рахунки обліку» з відкатом на батьківські об'єкти та значення за замовчуванням; нею користуються всі правила проводок.

## Що зробити
1. `beeone_app/ledger/resolver.py`: `account_for(purpose, organization, obj=None, warehouse=None, *, contract=None, currency=False, sign=None) -> AccountResult(account, expense_element)` — шукає перший знайдений запис у порядку: (P, O, X, W); (P, O, X, порожній); (P, порожня, X, W); (P, порожня, X, порожній); те саме для «батьків» X (для номенклатури — її категорія, потім групи номенклатури вгору за ієрархією; для договору — його контрагент; для статті — групи статей вгору); (P, O, порожній, W); (P, O, порожній, порожній); (P, порожня, порожній, порожній); інакше `default_account(...)` (BUH-045).
2. Для договору у валюті, відмінній від валюти обліку (`currency=True`), береться `currency_account` знайденого запису; якщо порожній — валютний відповідник з таблиці за замовчуванням (362/632).
3. Кеш результату на час проведення одного документа (`frappe.local.account_cache`, скидається на `on_submit`/`on_cancel` кінці).
4. Результат несе `expense_element` знайденого запису (або `other`). Рішення: у Ф2 елемент береться з регістру «Рахунки обліку» (`income_expense`), а не з поля `expense_element` статті; поле статті — лише початкове значення при заведенні запису (найближче до BAS, де елемент витрат — реквізит рахунку/статті витрат, але обліковий).

## Тести
- [x] `test_exact_key_wins` — є записи (stock, ТОВ Ромашка, товар X, склад W)→281 і (stock, усі, товар X, —)→282 → результат 281.
- [x] `test_org_item_no_warehouse` — немає запису зі складом: береться (P, O, X, порожній).
- [x] `test_all_orgs_item_warehouse` — (P, порожня, X, W) раніше за (P, порожня, X, порожній).
- [x] `test_item_falls_back_to_category` — запису для товару немає, є для його категорії → рахунок категорії.
- [x] `test_item_falls_back_to_parent_category` — є запис лише для батьківської категорії → беремо її.
- [x] `test_contract_falls_back_to_counterparty` — запису для договору немає, є для контрагента → рахунок контрагента.
- [x] `test_item_group_walks_up` — для статті: запис для батьківської групи статей.
- [x] `test_org_default_without_object` — (P, O, порожній, порожній) раніше за (P, порожня, порожній, порожній).
- [x] `test_global_default_record` — тільки (P, порожня, порожній, порожній) → цей рахунок.
- [x] `test_fallback_to_builtin_default` — жодного запису → `default_account`: для звичайного запасу `281`.
- [x] `test_currency_account_used` — договір у валюті, запис з `account = 361`, `currency_account = 362` → 362.
- [x] `test_currency_account_empty_uses_default_pair` — `currency_account` порожній, `account = 361` → 362; `631` → 632.
- [x] `test_expense_element_returned` — запис income_expense з `expense_element = labour` → результат несе `labour`; без запису — `other`.
- [x] `test_cache_per_document` — другий виклик з тими ж аргументами не читає БД; після `on_submit` кеш скинуто.
- [x] `test_other_contract_sign` — договір `other`, sign=debit → `377`, sign=credit → `685`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Таблиця вбудованих значень — BUH-045.
