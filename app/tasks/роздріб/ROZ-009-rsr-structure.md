---
id: ROZ-009
title: Звіт про роздрібні продажі — структура: DocType Retail Sales Report Doc, ТЧ «Запаси» і «Оплата карткою», нумерація «ЗР»
kind: structure
docs: роздріб/звіт-про-роздрібні-продажі.md
sections: Призначення; Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Права
depends: ROZ-001, ROZ-004, ROZ-006, ROZ-007, FND-003, FND-006, FND-007, FND-008, FND-010
needs: компанія/організації.md, компанія/структурні-одиниці.md, компанія/користувачі.md, контрагенти/контрагенти.md, контрагенти/договори-контрагентів.md, ціноутворення/види-цін.md, фінанси/напрями-діяльності.md, компанія/каси.md, гроші/еквайрингові-договори.md, номенклатура/номенклатура.md, номенклатура/характеристики.md, номенклатура/партії.md, номенклатура/ставки-пдв.md, номенклатура/класифікатор-одиниць.md
files: beeone_app/retail/doctype/retail_sales_report_doc/retail_sales_report_doc.json, beeone_app/retail/doctype/retail_sales_report_doc/retail_sales_report_doc.py, beeone_app/retail/doctype/retail_sales_report_item/retail_sales_report_item.json, beeone_app/retail/doctype/retail_sales_report_card_payment/retail_sales_report_card_payment.json, beeone_app/retail/platform.py, beeone_app/tests/factories/retail.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_009_rsr_structure.py
---

# Звіт про роздрібні продажі — структура: DocType Retail Sales Report Doc, ТЧ «Запаси» і «Оплата карткою», нумерація «ЗР»

## Мета
Існує документ `Retail Sales Report Doc` (підсумок за зміну/період) у двох видах — автоматизованому і неавтоматизованому; поля `retail_report` у Зміні, Чеку й Поверненні стають посиланнями на нього.

## Що зробити
1. DocType `Retail Sales Report Doc` (клас від `HiveFirmDocument`, submittable, `deletion_mark`). Нумерація: префікс `ЗР`, у межах організації й року.
2. Поля шапки: `posting_date`, `posting_time` (reqd); `operation_kind` Select `automated`/`non_automated` («Автоматизована»/«Неавтоматизована») reqd; `organization` Link `Organization` reqd; `store` Link `Business Unit` reqd; `pos_register` Link `POS Register`; `shift` Link `POS Shift`; `warehouse` Link `Business Unit` reqd; `period_from`, `period_to` Date reqd; `counterparty` Link `Counterparty` reqd; `contract` Link `Counterparty Contract` reqd; `price_type` Link `Price Type`; `vat_taxation` Data(40) reqd; `amount_includes_vat` Check, default 1; `business_line` Link `Business Line` reqd; `cash_box` Link `Cash Box`; `sales_cash`, `sales_card`, `returns_total`, `z_difference`, `cash_difference`, `document_amount`, `vat_amount` Currency(15,2); `summary_invoice` Link `Tax Invoice` (поле додається, коли існує DocType; до того Data(140)); `comment` Text.
3. ТЧ `inventory` (`Retail Sales Report Item`): `item` Link `Item` reqd; `item_variant`; `batch`; `qty` Float(15,3) reqd; `uom` Link `UOM` reqd; `conversion_factor` Float; `price`, `amount`, `vat_amount`, `total`, `cost` Currency(15,2); `vat_rate` Link `VAT Rate` reqd.
4. ТЧ `card_payments` (`Retail Sales Report Card Payment`): `acquiring_contract` Link `Acquiring Terminal` reqd; `amount` Currency(15,2) reqd.
5. Змінити в `POS Shift`, `POS Receipt`, `POS Return` поле `retail_report` на `Link` → `Retail Sales Report Doc` (файли `.json` тих DocType).
6. Права: «Бухгалтер», «Керівник» — читання і проведення (неавтоматизована); автоматизований звіт створює система; «Касир» — читання своїх. `DESK`, `POSTED_EDITABLE` (правила редагування — ROZ-160).
7. Фабрики `make_retail_sales_report(**values)` (неавтоматизований, 1 рядок) і `make_automated_retail_sales_report(shift)`.
8. Переклади.

## Тести
- [x] `test_header_fields` — поля з п. 2 з типами (`operation_kind` options `automated\nnon_automated`, `period_from` Date reqd).
- [x] `test_inventory_columns` — колонки з п. 3 (`cost` Currency, `qty` precision 3).
- [x] `test_card_payment_columns` — `acquiring_contract` Link reqd, `amount` Currency reqd.
- [x] `test_numbering_prefix` — номер починається з `ЗР`.
- [x] `test_retail_report_links_updated` — поле `retail_report` у `POS Shift`, `POS Receipt`, `POS Return` має `fieldtype == "Link"`, `options == "Retail Sales Report Doc"`.
- [x] `test_roles` — «Бухгалтер» створює і проводить; «Касир» лише читає.
- [x] `test_submittable_and_posted_editable` — `is_submittable == 1`; у `POSTED_EDITABLE`.
- [x] `test_factories` — `make_retail_sales_report()` повертає чернетку `non_automated` з 1 рядком.

## Поза межами
Поведінка, перевірки, створення зі зміни, рухи, друк — ROZ-150…ROZ-162.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
