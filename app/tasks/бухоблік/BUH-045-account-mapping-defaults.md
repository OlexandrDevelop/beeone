---
id: BUH-045
title: Рахунки обліку — вбудовані рахунки за замовчуванням і запис для предвизначених статей
kind: data
docs: бухоблік/рахунки-обліку.md
sections: Структура › Значення за замовчуванням (без записів); Хто пише (предвизначені статті)
depends: BUH-003, BUH-033, BUH-031, BUH-034, BUH-035
needs: фінанси/статті-доходів-і-витрат.md, номенклатура/перерахування.md, контрагенти/перерахування.md, компанія/перерахування.md
files: beeone_app/ledger/data/default_accounts.py, beeone_app/ledger/install.py, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_045_account_mapping_defaults.py
---

# Рахунки обліку — вбудовані рахунки за замовчуванням і запис для предвизначених статей

## Мета
Застосунок має вбудовану таблицю рахунків за замовчуванням (використовується, коли в регістрі немає запису) і початкові записи для предвизначених статей доходів і витрат.

## Що зробити
1. `beeone_app/ledger/data/default_accounts.py`: функція `default_account(purpose, *, item=None, warehouse=None, contract=None, currency=False, sign=None) -> str` повертає код рахунку за таблицею: `stock`: склад типу `retail_store` → 282; номенклатура з `replenishment_method = production` → 26; інша `item_type = stock` → 281; `consigned_stock` → 283; `revenue`: `item_type` ∈ {service, work} → 703; `production` → 701; інше → 702; `cost_of_sales`: service/work → 903; production → 901; інше → 902; `settlements`: `contract_kind` ∈ {with_customer, with_commission_agent} → 361 (валютний 362); ∈ {with_supplier, with_consignor} → 631 (632); `other` → 377 при `sign = debit`, 685 при `sign = credit`; `advances`: with_customer / with_commission_agent → 681; with_supplier / with_consignor → 371; `income_expense`: стаття витрат → 92 з елементом `other`, стаття доходів → 719; `payroll_expense` → 92.
2. Пріоритет номенклатури: `retail_store` (склад) раніше за `production`, `production` раніше за звичайний запас.
3. Рішення (найближче до BAS): для договору виду «Інше» рахунок за замовчуванням вибирає викликач за знаком сальдо за документом розрахунків: дебет — 377, кредит — 685.
4. `install_default_mappings()` (ідемпотентна, після створення предвизначених статей) записує в регістр (призначення `income_expense`, організація і склад порожні, об'єкт — стаття) пари «рахунок / елемент витрат»: доходи — `exchange_gain` → 714; `other_income`, `charity_aid`, `surplus_income`, `payable_write_off_income` → 719; `commission_income` → 703. Витрати (елемент `other`, якщо не вказано інакше) — `cost_of_assets_sold` → 972; `asset_write_off` → 976; `shortage` → 947; `bank_services`, `acquirer_commission`, `commission_expense`, `other_expenses` → 949; `loan_interest` → 951; `bad_debt` → 944; `exchange_loss` → 945; `materials` → 23 (елемент `materials`); `payroll` → 23 (`labour`); `social_contributions` → 23 (`social`); `depreciation` → 91 (`depreciation`). Для `sales_revenue` і `cost_of_goods` запис не створюється (рахунок береться за номенклатурою).

## Тести
- [x] `test_stock_retail_store_282` — `default_account("stock", warehouse=<retail_store>, item=<stock>)` → `282`.
- [x] `test_stock_production_26` — номенклатура з `production` на звичайному складі → `26`.
- [x] `test_stock_plain_281` — звичайний запас → `281`.
- [x] `test_consigned_283` — `consigned_stock` → `283`.
- [x] `test_revenue_variants` — service → `703`, work → `703`, production → `701`, інший запас → `702`.
- [x] `test_cost_variants` — service → `903`, production → `901`, інший → `902`.
- [x] `test_settlements_by_contract_kind` — with_customer → `361`, with_commission_agent → `361`, with_supplier → `631`, with_consignor → `631`; з `currency=True` → `362` і `632`.
- [x] `test_settlements_other_by_sign` — `other` + debit → `377`, + credit → `685`.
- [x] `test_advances_by_contract_kind` — with_customer → `681`, with_supplier → `371`.
- [x] `test_income_expense_defaults` — стаття витрат → `92` (елемент `other`), стаття доходів → `719`; `payroll_expense` → `92`.
- [x] `test_install_default_mappings_idempotent` — після двох викликів `install_default_mappings()` кількість записів не змінилась.
- [x] `test_predefined_item_mappings` — запис для `exchange_loss` → 945; `depreciation` → 91 з елементом `depreciation`; `payroll` → 23, елемент `labour`; `bad_debt` → 944; `exchange_gain` → 714; для `sales_revenue` і `cost_of_goods` записів немає.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Пошук запису за ключем і ланцюжок відкатів — BUH-046.
