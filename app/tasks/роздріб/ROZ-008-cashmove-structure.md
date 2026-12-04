---
id: ROZ-008
title: Службове внесення / видача — структура: DocType POS Cash Movement, нумерація «СВ», права
kind: structure
docs: роздріб/службове-внесення-видача.md
sections: Призначення; Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Права
depends: ROZ-001, ROZ-004, FND-003, FND-006, FND-007, FND-008, FND-010
needs: компанія/організації.md, компанія/каси.md, компанія/банківські-рахунки.md, компанія/валюти.md, компанія/користувачі.md
files: beeone_app/retail/doctype/pos_cash_movement/pos_cash_movement.json, beeone_app/retail/doctype/pos_cash_movement/pos_cash_movement.py, beeone_app/retail/platform.py, beeone_app/tests/factories/retail.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_008_pos_cash_movement_structure.py
---

# Службове внесення / видача — структура: DocType POS Cash Movement, нумерація «СВ», права

## Мета
Існує документ `POS Cash Movement` (службове внесення / видача готівки каси РРО) з усіма полями шапки.

## Що зробити
1. DocType `POS Cash Movement` (клас від `HiveFirmDocument`, submittable, `deletion_mark`). Нумерація: префікс `СВ`, у межах організації й року. Табличних частин і підсумків немає.
2. Поля: `posting_date`, `posting_time` (reqd); `operation_kind` Select (`CASH_MOVEMENT_KIND`) reqd, default `service_in`; `organization` Link `Organization` reqd; `pos_register` Link `POS Register` reqd; `shift` Link `POS Shift` reqd; `cash_box` Link `Cash Box`; `bank_account` Link `Bank Account`; `counterparty_kind` Select «Каса організації»/«Банк (інкасація)» (ідентифікатори `cash_box`, `bank`) reqd, default `cash_box`; `amount` Currency(15,2) reqd; `currency` Link `Currency` reqd; `purpose` Data(250); `cashier` Link `User` reqd; `fiscal_code` Data(40); `receipt_status` Select (`RECEIPT_STATUS`) reqd, default `draft`; `provider_message` Text; `comment` Text.
3. Права: «Касир» — внесення/видача на своїй зміні (видача понад ліміт — «Керівник»), «Бухгалтер» — читання. `DESK`, `POSTED_EDITABLE` (лише `comment` і `purpose`).
4. Фабрика `make_pos_cash_movement(**values)` (внесення 100,00 у відкритій зміні).
5. Переклади.

## Тести
- [x] `test_header_fields` — поля з п. 2 з типами (`purpose` Data 250, `amount` Currency reqd, `fiscal_code` Data 40).
- [x] `test_operation_kind_options` — опції `operation_kind` = `options("CASH_MOVEMENT_KIND")`; default `service_in`.
- [x] `test_counterparty_kind_options` — `cash_box`, `bank`; default `cash_box`.
- [x] `test_submittable_and_numbering` — `is_submittable == 1`; номер починається з `СВ`.
- [x] `test_default_status_draft` — `receipt_status == "draft"`.
- [x] `test_roles` — «Касир» створює; «Бухгалтер» лише читає.
- [x] `test_posted_editable_registered` — `POS Cash Movement` у `POSTED_EDITABLE`.
- [x] `test_factory` — `make_pos_cash_movement()` повертає чернетку з `amount == 100`.

## Поза межами
Поведінка, перевірки, рухи, автоматичні документи інкасації — ROZ-130…ROZ-142.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
