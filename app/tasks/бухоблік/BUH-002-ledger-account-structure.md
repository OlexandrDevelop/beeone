---
id: BUH-002
title: План рахунків — DocType «Ledger Account», ТЧ «Субконто», запис «Chart of Accounts»
kind: structure
docs: бухоблік/план-рахунків.md
sections: Призначення (відповідність полів запису Chart of Accounts); Структура; Поля; Табличні частини; Права
depends: BUH-001, BUH-006, FND-006, FND-007
files: beeone_app/ledger/doctype/ledger_account/ledger_account.json, beeone_app/ledger/doctype/ledger_account/ledger_account.py, beeone_app/ledger/doctype/ledger_account_subconto/ledger_account_subconto.json, beeone_app/ledger/chart.py, beeone_app/ledger/platform.py, beeone_app/tests/factories/ledger.py
tests: beeone_app/tests/ledger/test_buh_002_ledger_account_structure.py
---

# План рахунків — DocType «Ledger Account», ТЧ «Субконто», запис «Chart of Accounts»

## Мета
Є DocType `Ledger Account` з ТЧ субконто та запис платформи `Chart of Accounts` для нього; рахунки можна створювати й використовувати як посилання.

## Що зробити
1. DocType `Ledger Account` (Ledger, `HiveFirmCatalog`, дерево: `is_tree` через `parent_account`, `nsm_parent_field = parent_account`). Ім'я запису = код (`autoname = "field:code"`). Поля: `code` (Data 10, обов'язкове), `account_name` (Data 150, обов'язкове), `parent_account` (Link `Ledger Account`), `account_kind` (Select з `ACCOUNT_KIND`, обов'язкове, за замовчуванням `active_passive`), `is_group` (Check, read-only), `off_balance`, `quantity_accounting`, `currency_accounting` (Check), `is_predefined` (Check, hidden), `description` (Text), `deletion_mark` (Check, hidden). `title` у посиланнях: «{код} {найменування}» (`show_title_field_in_link`, `title_field` — обчислюване поле `display_title`), `search_fields = "code,account_name"`.
2. Дочірній DocType `Ledger Account Subconto` (`istable`): `subconto_kind` (Link `Subconto Kind`, обов'язкове), `turnover_only` (Check); номер рядка `idx` = стандартне поле, максимум 3 рядки.
3. `beeone_app/ledger/chart.py`: функція `ensure_chart_of_accounts()` створює (ідемпотентно) запис `Chart of Accounts` з відповідностями: `account_doctype = Ledger Account`, `code_field = code`, `parent_account_field = parent_account`, `group_field = is_group`, `off_balance_field = off_balance`, `quantity_accounting_field = quantity_accounting`, `currency_accounting_field = currency_accounting`, `subconto_table_field = subconto`, `subconto_type_field = subconto_kind`, `subconto_type_doctype = Subconto Kind`, `subconto_reference_doctype_field = reference_doctype`, `subconto_is_dynamic_field = is_dynamic`, `subconto_turnover_only_field = turnover_only`; викликається з `after_install`/`after_migrate`; після неї `accounting_meta.validate_chart_of_accounts` не кидає помилок.
4. Права: читання — ролі з доступом до бухобліку (Бухгалтер, Керівник); створення, зміна — Бухгалтер, Адміністратор; обмежень на рівні записів немає. `DESK["ledger"]` доповнити `Ledger Account`.
5. Фабрика `make_ledger_account(code=None, **values)` (унікальний цифровий код, вид `active_passive`, субконто за параметром `subconto=["counterparty", ...]`; створює потрібні види через `make_subconto_kind`).

## Тести
- [x] `test_doctype_fields` — усі поля з таблиці «Поля» існують з типами з опису; `account_kind` — Select з трьома значеннями.
- [x] `test_subconto_child_table` — ТЧ `subconto` складається з `subconto_kind` (обов'язкова) і `turnover_only`.
- [x] `test_name_equals_code` — рахунок з `code = "281"` має `name == "281"`.
- [x] `test_chart_record_created` — після `ensure_chart_of_accounts()` є запис `Chart of Accounts` для `Ledger Account` з усіма 13 відповідностями полів.
- [x] `test_chart_record_idempotent` — повторний виклик не створює другий запис.
- [x] `test_chart_validates` — `frappe.beeone.accounting_meta.validate_chart_of_accounts` для запису не кидає помилок.
- [x] `test_link_title` — подання посилання на рахунок «361 Розрахунки з вітчизняними покупцями» = «361 Розрахунки з вітчизняними покупцями»; пошук за початком коду `36` знаходить 361.
- [x] `test_permissions` — Бухгалтер створює рахунок; користувач без ролі бухобліку не читає.
- [x] `test_factory` — `make_ledger_account(subconto=["counterparty", "contract"])` повертає рахунок з двома рядками субконто.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Перевірки й поведінка полів — BUH-024…027; дані предвизначених рахунків — BUH-030…035; форми — BUH-028.
