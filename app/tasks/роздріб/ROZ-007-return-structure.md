---
id: ROZ-007
title: Повернення по чеку — структура: DocType POS Return, ТЧ «Запаси», «Серійні номери», «Повернення коштів», нумерація «ЧП»
kind: structure
docs: роздріб/повернення-по-чеку.md
sections: Призначення; Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Права
depends: ROZ-001, ROZ-006, FND-003, FND-006, FND-007, FND-008, FND-010
needs: компанія/організації.md, компанія/структурні-одиниці.md, компанія/користувачі.md, компанія/валюти.md, контрагенти/контрагенти.md, контрагенти/договори-контрагентів.md, номенклатура/номенклатура.md, номенклатура/характеристики.md, номенклатура/партії.md, номенклатура/ставки-пдв.md, номенклатура/серійні-номери.md, номенклатура/класифікатор-одиниць.md
files: beeone_app/retail/doctype/pos_return/pos_return.json, beeone_app/retail/doctype/pos_return/pos_return.py, beeone_app/retail/doctype/pos_return_item/pos_return_item.json, beeone_app/retail/doctype/pos_return_serial/pos_return_serial.json, beeone_app/retail/doctype/pos_return_payment/pos_return_payment.json, beeone_app/retail/platform.py, beeone_app/tests/factories/retail.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_007_pos_return_structure.py
---

# Повернення по чеку — структура: DocType POS Return, ТЧ «Запаси», «Серійні номери», «Повернення коштів», нумерація «ЧП»

## Мета
Існує документ `POS Return` (повернення по чеку) з полями шапки й ТЧ «Запаси», «Серійні номери», «Повернення коштів».

## Що зробити
1. DocType `POS Return` (клас від `HiveFirmDocument`, submittable, `deletion_mark`). Нумерація: префікс `ЧП`, у межах каси й року. Один вид операції.
2. Поля шапки: `posting_date`, `posting_time` (reqd); `receipt_uid` Data(36) reqd, read_only, unique; `receipt` Link `POS Receipt` reqd; `organization` Link `Organization` reqd; `pos_register` Link `POS Register` reqd; `shift` Link `POS Shift` reqd; `warehouse` Link `Business Unit` reqd; `cashier` Link `User` reqd; `reason` Data(250) reqd; `receipt_status` Select (`RECEIPT_STATUS`) reqd, default `draft`; `counterparty` Link `Counterparty` reqd; `contract` Link `Counterparty Contract` reqd; `currency` Link `Currency` reqd; `fiscal_code` Data(40); `fiscal_datetime` Datetime; `fiscal_qr` Data(250); `fiscal_mode` Select (`FISCAL_MODE`) reqd, default `online`; `provider_message` Text; `document_amount`, `vat_amount` Currency(15,2); `retail_report` Data(140) (стане Link у ROZ-009); `comment` Text.
3. ТЧ `inventory` (`POS Return Item`): `receipt_row` Int reqd; `item` Link `Item` reqd; `item_variant`; `batch`; `qty` Float(15,3) reqd; `uom` Link `UOM` reqd; `conversion_factor` Float; `price`, `amount`, `vat_amount`, `total` Currency(15,2) reqd; `vat_rate` Link `VAT Rate` reqd; `restock` Check, default 1.
4. ТЧ `serial_numbers` (`POS Return Serial`): `inventory_row` Int reqd; `serial_number` Link `Serial Number` reqd.
5. ТЧ `payments` (`POS Return Payment`): `payment_kind` Select (`PAYMENT_KIND`) reqd; `amount` Currency(15,2) reqd; `auth_code` Data(20); `rrn` Data(20).
6. Права: «Касир» з `can_refund` — створення, проведення; «Керівник» — без обмежень; «Бухгалтер» — читання; RLS за касою. `DESK`, `POSTED_EDITABLE` (лише `comment`).
7. Фабрика `make_pos_return(**values)`: повернення всієї кількості першого рядка фіскалізованого чека (`make_fiscalized_pos_receipt`), готівкою.
8. Переклади.

## Тести
- [x] `test_header_fields` — поля шапки з п. 2 з типами (`reason` Data 250 reqd, `receipt` Link `POS Receipt` reqd).
- [x] `test_inventory_columns` — колонки з п. 3 (`receipt_row` Int reqd, `restock` Check default 1).
- [x] `test_serial_and_payment_columns` — ТЧ `serial_numbers` і `payments` з колонками з п. 4–5.
- [x] `test_submittable` — `is_submittable == 1`.
- [x] `test_numbering_prefix` — номер починається з `ЧП`.
- [x] `test_default_status_draft` — `receipt_status == "draft"`, `fiscal_mode == "online"`.
- [x] `test_roles` — «Касир» створює; «Бухгалтер» лише читає.
- [x] `test_posted_editable_registered` — `POS Return` у `POSTED_EDITABLE`.
- [x] `test_factory` — `make_pos_return()` повертає чернетку з посиланням на чек і одним рядком.

## Поза межами
Поведінка, перевірки, рухи, друк — ROZ-100…ROZ-116.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
