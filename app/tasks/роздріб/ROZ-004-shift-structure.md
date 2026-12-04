---
id: ROZ-004
title: Зміна РРО — структура: DocType POS Shift, нумерація «ЗМ», права
kind: structure
docs: роздріб/зміна.md
sections: Призначення; Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Права
depends: ROZ-001, ROZ-003, FND-003, FND-006, FND-007, FND-008, FND-010
needs: компанія/організації.md, компанія/структурні-одиниці.md, компанія/користувачі.md, компанія/нумерація.md
files: beeone_app/retail/doctype/pos_shift/pos_shift.json, beeone_app/retail/doctype/pos_shift/pos_shift.py, beeone_app/retail/platform.py, beeone_app/tests/factories/retail.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_004_pos_shift_structure.py
---

# Зміна РРО — структура: DocType POS Shift, нумерація «ЗМ», права

## Мета
Існує документ `POS Shift` (не проводиться) з усіма полями шапки опису, нумерацією й правами; фабрика створює відкриту зміну без звернення до провайдера.

## Що зробити
1. DocType `POS Shift` (клас від `HiveFirmDocument`, **не** submittable; рухів не створює; `title_field` = `name`). Нумерація платформи: префікс `ЗМ`, номер у межах організації й року (запис `Numbering Setting` додає підсистема `компанія`; тут лише `"autoname": "numbering"`).
2. Поля: `posting_date` Date, `posting_time` Time (reqd); `organization` Link `Organization` reqd; `pos_register` Link `POS Register` reqd; `store` Link `Business Unit` reqd; `cashier` Link `User` reqd; `shift_state` Select (`SHIFT_STATE`) reqd, default `open`; `shift_id` Data(40); `closed_at` Datetime; `z_report_no` Data(40); `opening_cash` Currency(15,2) reqd; `sell_cash`, `sell_card`, `return_cash`, `return_card`, `service_in`, `service_out` Currency(15,2); `receipts_count`, `returns_count` Int; `expected_cash` Currency(15,2); `counted_cash` Currency(15,2); `cash_difference` Currency(15,2); `fiscal_mode` Select (`FISCAL_MODE`) reqd, default `online`; `retail_report` Link `Retail Sales Report Doc` (поле додає задача ROZ-009, тут Data(140), що замінюється — див. «Поза межами»); `provider_message` Text; `comment` Text; `deletion_mark` Check.
3. Підсумкові формули `expected_cash`, `cash_difference` реалізує ROZ-050; тут поля лише read_only.
4. Права: відкриття/закриття — «Касир», «Керівник»; читання — «Бухгалтер»; зміна закритої — «Адміністратор».
5. Запис у `DESK`; **не** додавати в `POSTED_EDITABLE` (документ не проводиться; редагування на місці описує ROZ-051). Фабрики `make_pos_shift(**values)` (стан `open`, `opening_cash = 0`, каса — `make_pos_register`, `cashier` — користувач з рядка ТЧ «Касири» каси) і `make_closed_pos_shift`.
6. Переклади.

## Тести
- [x] `test_header_fields` — поля з п. 2 з типами й `reqd` (`opening_cash` Currency, `shift_id` Data 40, `z_report_no` Data 40).
- [x] `test_not_submittable` — `is_submittable == 0`.
- [x] `test_default_state_open_and_mode_online` — нова зміна має `shift_state == "open"`, `fiscal_mode == "online"`.
- [x] `test_numbering_prefix` — номер нової зміни починається з `ЗМ` (за наявності запису нумерації з фабрики `make_numbering_setting("POS Shift", "ЗМ")`).
- [x] `test_roles` — «Касир» створює зміну; «Бухгалтер» лише читає (`PermissionError` на `save`).
- [x] `test_factory_open_shift` — `make_pos_shift()` повертає зміну `open` з касою, магазином, касиром з каси.
- [x] `test_factory_closed_shift` — `make_closed_pos_shift()` має `shift_state == "closed"` і непорожній `z_report_no`.
- [x] `test_desk_but_not_posted_editable` — `POS Shift` є в `DESK` і відсутній у `POSTED_EDITABLE`.

## Поза межами
Усе, що не структура: ROZ-050…ROZ-059. Поле `retail_report` стає `Link` на `Retail Sales Report Doc` у ROZ-009 (та задача змінює це поле).

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
