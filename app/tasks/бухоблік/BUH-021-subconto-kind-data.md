---
id: BUH-021
title: Види субконто — 15 предвизначених елементів
kind: data
docs: бухоблік/види-субконто.md
sections: Структура › Предвизначені елементи
depends: BUH-001
files: beeone_app/ledger/data/subconto_kinds.py, beeone_app/ledger/install.py, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_021_subconto_kind_data.py
---

# Види субконто — 15 предвизначених елементів

## Мета
Після встановлення застосунку існують 15 предвизначених видів субконто, на які спираються рахунки і правила проводок.

## Що зробити
1. Дані (код → найменування → тип значення → динамічний): `counterparty` Контрагенти → Counterparty; `contract` Договори → Counterparty Contract; `settlement_document` Документи розрахунків з контрагентами → динамічний; `item` Номенклатура → Item; `item_category` Номенклатурні групи → Item Category; `warehouse` Склади → Business Unit; `department` Підрозділи → Business Unit; `cash_box` Каси → динамічний (`Cash Box`, `POS Register`); `bank_account` Банківські рахунки → Bank Account; `cash_flow_item` Статті руху грошових коштів → Cash Flow Item; `income_expense_item` Статті доходів і витрат → Income Expense Item; `employee` Працівники → Employee; `earning_kind` Види нарахувань і утримань → Earning Deduction Kind; `fixed_asset` Необоротні активи → Fixed Asset; `tax_kind` Податки і збори → Tax Kind.
2. `settlement_document.allowed_doctypes` — DocType документів, що пишуть у регістри розрахунків з покупцями і постачальниками (продажі, закупівлі, гроші, взаємозалік, коригування боргу): перелік уточнюється конфігурацією `ledger.data.SETTLEMENT_DOCTYPES` (список імен DocType; перелік береться з описів `взаєморозрахунки/регістр-розрахунки-з-покупцями.md`, `…-з-постачальниками.md`).
3. Функція `install_subconto_kinds()` ідемпотентна (повторний запуск не дублює), викликається з `after_install` і `after_migrate`; всі записи `is_predefined = 1`.
4. Переклади найменувань (en-ідентифікатори, uk — як у таблиці).

## Тести
- [x] `test_fifteen_predefined_exist` — після `install_subconto_kinds()` є рівно 15 записів з `is_predefined = 1`, коди з опису.
- [x] `test_names_and_types` — `item` → «Номенклатура», `reference_doctype = Item`; `warehouse` і `department` обидва → `Business Unit`.
- [x] `test_dynamic_kinds` — `settlement_document` і `cash_box` мають `is_dynamic = 1`, `reference_doctype` порожній.
- [x] `test_cash_box_allowed_doctypes` — `cash_box.allowed_doctypes` = `Cash Box, POS Register`.
- [x] `test_settlement_document_allowed_not_empty` — `settlement_document.allowed_doctypes` непорожній, кожен — існуючий DocType або DocType, що буде створений (не перевіряється існування, лише формат).
- [x] `test_idempotent` — повторний виклик не змінює кількість записів і не затирає змінену користувачем назву: після зміни «Контрагенти» на «Клієнти» повторний виклик залишає «Клієнти».
- [x] `test_user_can_add_custom_kind` — власний вид `projects` створюється з `is_predefined = 0`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Створення DocType — BUH-001. DocType-и значень створюються задачами своїх підсистем (посилання перевіряються лише в тестах, що мають ці DocType).
