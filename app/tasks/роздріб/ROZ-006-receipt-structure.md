---
id: ROZ-006
title: Чек — структура: DocType POS Receipt, ТЧ «Запаси», «Серійні номери», «Оплата», нумерація «Ч», права
kind: structure
docs: роздріб/чек.md
sections: Призначення; Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Права
depends: ROZ-001, ROZ-004, FND-003, FND-006, FND-007, FND-008, FND-010
needs: компанія/організації.md, компанія/структурні-одиниці.md, компанія/користувачі.md, компанія/валюти.md, контрагенти/контрагенти.md, контрагенти/договори-контрагентів.md, ціноутворення/дисконтні-картки.md, ціноутворення/види-цін.md, фінанси/напрями-діяльності.md, гроші/еквайрингові-договори.md, номенклатура/номенклатура.md, номенклатура/характеристики.md, номенклатура/партії.md, номенклатура/ставки-пдв.md, номенклатура/серійні-номери.md, ціноутворення/автоматичні-знижки.md, номенклатура/класифікатор-одиниць.md, номенклатура/одиниці-виміру.md
files: beeone_app/retail/doctype/pos_receipt/pos_receipt.json, beeone_app/retail/doctype/pos_receipt/pos_receipt.py, beeone_app/retail/doctype/pos_receipt_item/pos_receipt_item.json, beeone_app/retail/doctype/pos_receipt_serial/pos_receipt_serial.json, beeone_app/retail/doctype/pos_receipt_payment/pos_receipt_payment.json, beeone_app/retail/platform.py, beeone_app/tests/factories/retail.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_006_pos_receipt_structure.py
---

# Чек — структура: DocType POS Receipt, ТЧ «Запаси», «Серійні номери», «Оплата», нумерація «Ч», права

## Мета
Існує документ `POS Receipt` (роздрібний чек) з усіма полями шапки й трьома табличними частинами; решта задач додають поведінку, перевірки, фіскалізацію і рухи.

## Що зробити
1. DocType `POS Receipt` (клас від `HiveFirmDocument`, submittable, `deletion_mark`, `title_field` = `name`). Нумерація: префікс `Ч`, у межах каси РРО й року (`"autoname": "numbering"`, дані нумерації — підсистема `компанія`). Один вид операції — «Продаж».
2. Поля шапки (ідентифікатор — тип): `posting_date` Date, `posting_time` Time (reqd); `receipt_uid` Data(36) reqd, read_only, unique; `organization` Link `Organization` reqd; `pos_register` Link `POS Register` reqd; `shift` Link `POS Shift` reqd; `store` Link `Business Unit` reqd; `warehouse` Link `Business Unit` reqd; `cashier` Link `User` reqd; `receipt_status` Select (`RECEIPT_STATUS`) reqd, default `draft`; `counterparty` Link `Counterparty` reqd; `contract` Link `Counterparty Contract` reqd; `discount_card` Link `Discount Card`; `price_type` Link `Price Type` reqd; `currency` Link `Currency` reqd; `vat_taxation` Select (значення — перерахування `Типи оподаткування ПДВ` підсистеми `номенклатура`/`пдв`; тут Data(40), якщо цього переліку ще немає) reqd; `amount_includes_vat` Check, default 1; `business_line` Link `Business Line` reqd; `acquiring_contract` Link `Acquiring Terminal`; `fiscal_code` Data(40); `fiscal_datetime` Datetime; `fiscal_qr` Data(250); `fiscal_mode` Select (`FISCAL_MODE`) reqd, default `online`; `provider_message` Text; `receipt_email` Data(100); `cash_received` Currency(15,2); `change` Currency(15,2); `document_amount`, `vat_amount`, `discount_amount` Currency(15,2); `retail_report` Data(140) (стане Link у ROZ-009); `comment` Text. Поле `owner` — стандартне поле Frappe.
3. ТЧ `inventory` (`POS Receipt Item`): `idx`-нумерація стандартна; `item` Link `Item` reqd; `item_variant` Link `Item Variant`; `batch` Link `Item Batch`; `barcode` Data(50); `qty` Float(15,3) reqd; `uom` Link `UOM` reqd; `conversion_factor` Float; `price` Currency(15,2) reqd; `discount_percent` Percent(5,2); `discount_amount` Currency(15,2); `amount` Currency(15,2) reqd; `vat_rate` Link `VAT Rate` reqd; `vat_amount` Currency(15,2) reqd; `total` Currency(15,2) reqd; `auto_discount` Link `Automatic Discount`.
4. ТЧ `serial_numbers` (`POS Receipt Serial`): `inventory_row` Int reqd; `serial_number` Link `Serial Number` reqd.
5. ТЧ `payments` (`POS Receipt Payment`): `payment_kind` Select (`PAYMENT_KIND`) reqd; `amount` Currency(15,2) reqd; `auth_code` Data(20); `rrn` Data(20); `card_mask` Data(19).
6. Права: «Касир» — створення, проведення, скасування чернеток своєї зміни (RLS за касою); «Керівник» — повні; «Бухгалтер» — читання. Запис у `DESK` («Роздріб»), `POSTED_EDITABLE` (редагування фіскалізованого — лише `comment`, правило ROZ-087), журнал змін не вмикається.
7. Фабрики `make_pos_receipt(**values)` (чернетка в відкритій зміні, один рядок, оплата готівкою), `make_fiscalized_pos_receipt(**values)` (статус `fiscalized`, `fiscal_code` «EMU-0001-1-00001», проведений).
8. Переклади.

## Тести
- [x] `test_header_fields` — поля шапки з п. 2 існують з типами й `reqd` (`receipt_uid` Data 36 unique, `fiscal_code` Data 40, `fiscal_qr` Data 250, `receipt_email` Data 100).
- [x] `test_inventory_columns` — ТЧ `inventory` має колонки з п. 3 (`qty` Float precision 3, `discount_percent` Percent, `vat_rate` Link `VAT Rate`).
- [x] `test_serial_and_payment_columns` — ТЧ `serial_numbers` (`inventory_row`, `serial_number`) і `payments` (`payment_kind`, `amount`, `auth_code` Data 20, `rrn` Data 20, `card_mask` Data 19).
- [x] `test_submittable_with_deletion_mark` — `is_submittable == 1`, поле `deletion_mark` є.
- [x] `test_default_status_draft_and_mode_online` — нова чернетка має `receipt_status == "draft"`, `fiscal_mode == "online"`, `amount_includes_vat == 1`.
- [x] `test_numbering_prefix_per_register` — номери двох чеків однієї каси `Ч…-1`, `Ч…-2`; на іншій касі нумерація окрема.
- [x] `test_roles` — «Касир» створює чек; «Бухгалтер» лише читає.
- [x] `test_cashier_rls_by_register` — касир каси А не бачить чеків каси Б (User Permission за касою).
- [x] `test_posted_editable_registered` — `POS Receipt` у `POSTED_EDITABLE`.
- [x] `test_factories` — `make_pos_receipt()` повертає чернетку з 1 рядком; `make_fiscalized_pos_receipt()` — `docstatus == 1`, `receipt_status == "fiscalized"`.

## Поза межами
Усе, що не структура, — ROZ-070…ROZ-090.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
