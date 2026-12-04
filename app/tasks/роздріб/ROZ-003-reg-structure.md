---
id: ROZ-003
title: Каса РРО — структура: DocType POS Register і ТЧ «Касири», права
kind: structure
docs: роздріб/каси-рро.md
sections: Призначення; Структура; Поля; Табличні частини; Права
depends: ROZ-001, ROZ-002, FND-003, FND-006, FND-007, FND-008, FND-010
needs: компанія/організації.md, компанія/структурні-одиниці.md, компанія/каси.md, компанія/валюти.md, ціноутворення/види-цін.md, гроші/еквайрингові-договори.md, контрагенти/контрагенти.md, контрагенти/договори-контрагентів.md, фінанси/напрями-діяльності.md, компанія/користувачі.md, зарплата/співробітники.md
files: beeone_app/retail/doctype/pos_register/pos_register.json, beeone_app/retail/doctype/pos_register/pos_register.py, beeone_app/retail/doctype/pos_register_cashier/pos_register_cashier.json, beeone_app/retail/platform.py, beeone_app/tests/factories/retail.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_003_pos_register_structure.py
---

# Каса РРО — структура: DocType POS Register і ТЧ «Касири», права

## Мета
Існує довідник `POS Register` (каса роздрібного магазину) з ТЧ «Касири» і правами ролей; решта задач каси додає поведінку й перевірки.

## Що зробити
1. DocType `POS Register` (клас від `HiveFirmCatalog`; `autoname` — `code`; `title_field` = `title`; показ у формі вибору — «{title}», магазин, провайдер; пошук за `title`). Ієрархії, власника, предвизначених елементів немає.
2. Поля шапки: `code` Data(9) read_only; `title` Data(100) reqd; `organization` Link `Organization` reqd; `store` Link `Business Unit` reqd; `warehouse` Link `Business Unit` reqd; `fiscal_device` Link `Fiscal Device Setting` reqd; `cash_box` Link `Cash Box` reqd; `currency` Link `Currency` reqd, read_only; `price_type` Link `Price Type` reqd; `acquiring_contract` Link `Acquiring Terminal`; `retail_customer` Link `Counterparty` reqd; `retail_contract` Link `Counterparty Contract` reqd; `business_line` Link `Business Line` reqd; `allow_negative_stock` Check; `print_receipt` Check; `deletion_mark` Check; `disabled` Check hidden read_only (дзеркало `deletion_mark`, як у ROZ-002).
3. ТЧ `cashiers` (дочірній DocType `POS Register Cashier`): `user` Link `User` reqd; `employee` Link `Employee`; `can_close_shift` Check; `can_refund` Check.
4. Права: читання — «Касир», «Бухгалтер», «Керівник»; створення, зміна — «Адміністратор», «Керівник».
5. Запис у `DESK` розділу «Роздріб»; фабрика `make_pos_register(**values)` (магазин — `make("Business Unit", unit_type="retail_store", retail_point_kind="automated")`, склад = магазин, пристрій — `make_fiscal_device_setting`, валюта UAH, решта — через `make()`).
6. Переклади.

## Тести
- [x] `test_header_fields` — поля з п. 2 існують з типами, зв'язками й `reqd` (`title` Data 100, `code` Data 9, `currency` read_only).
- [x] `test_link_targets` — `store`, `warehouse` → `Business Unit`; `fiscal_device` → `Fiscal Device Setting`; `acquiring_contract` → `Acquiring Terminal`; `retail_customer` → `Counterparty`; `retail_contract` → `Counterparty Contract`; `cash_box` → `Cash Box`.
- [x] `test_cashiers_child_table` — ТЧ `cashiers` має колонки `user` (reqd), `employee`, `can_close_shift`, `can_refund`.
- [x] `test_cashier_roles_can_read_not_write` — «Касир» читає, але `save()` → `PermissionError`.
- [x] `test_manager_can_write` — «Керівник» створює і змінює касу.
- [x] `test_accountant_read_only` — «Бухгалтер» читає, не змінює.
- [x] `test_disabled_mirrors_deletion_mark` — як у ROZ-002.
- [x] `test_factory` — `make_pos_register()` повертає записану касу; `currency` — гривня.
- [x] `test_desk_registered` — `POS Register` у розділі «Роздріб».

## Поза межами
Заповнення, обмеження вибору, перевірки, ТЧ «Касири» — ROZ-040…ROZ-044.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
