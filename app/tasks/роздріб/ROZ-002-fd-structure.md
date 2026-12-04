---
id: ROZ-002
title: Фіскальний пристрій / ПРРО — структура: DocType Fiscal Device Setting, секрети, права
kind: structure
docs: роздріб/фіскальні-пристрої.md
sections: Призначення; Структура; Поля; Табличні частини; Права
depends: ROZ-001, FND-003, FND-006, FND-007, FND-008, FND-010
needs: компанія/організації.md, звітність/налаштування-подання.md, компанія/нумерація.md
files: beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting.json, beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting.py, beeone_app/retail/platform.py, beeone_app/tests/factories/retail.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_002_fiscal_device_structure.py
---

# Фіскальний пристрій / ПРРО — структура: DocType Fiscal Device Setting, секрети, права

## Мета
Існує DocType `Fiscal Device Setting` (налаштування підключення до провайдера фіскалізації) з усіма полями опису, захищеними секретами й правами ролей.

## Що зробити
1. DocType `Fiscal Device Setting` (клас від `HiveFirmCatalog`, не submittable, `autoname` — `code`, `title_field` = `title`, пошук за `title`, `fiscal_number`; подання в посиланнях «{title} ({провайдер})»). Модуль `retail`.
2. Поля (ідентифікатор — тип Frappe — обов'язкове): `code` Data(9), read_only, автоматично; `title` Data(100) reqd; `organization` Link `Organization` reqd; `provider` Select (`beeone_app/retail/enums.py`, `FISCAL_PROVIDER`) reqd; `fiscal_number` Data(20) reqd; `serial_number` Data(20); `license_key` Password; `provider_login` Data(100); `provider_password` Password; `kep_setting` Link `Reporting Setting`; `api_url` Data(250); `test_mode` Check; `allow_offline` Check; `offline_limit_hours` Int; `auto_close_time` Time; `connection_state` Select (`FISCAL_MODE`), read_only; `last_check` Datetime, read_only; `deletion_mark` Check; `disabled` Check, hidden, read_only — дзеркало `deletion_mark` (опис називає це поле «Позначка на видалення» ідентифікатором `disabled`; обидва ідентифікатори підтримуються, `disabled` завжди дорівнює `deletion_mark`).
3. Поля `license_key`, `provider_login`, `provider_password` та `kep_setting` — `permlevel` 1 (секрети, право лише в «Адміністратор» і «Керівник»); `api_url` — `permlevel` 2 (лише «Адміністратор»).
4. Права: читання — «Бухгалтер», «Керівник», «Касир» (без полів `permlevel` ≥ 1); створення, зміна — «Адміністратор», «Керівник».
5. Табличних частин немає. Запис у `DESK` розділу «Роздріб» у `beeone_app/retail/platform.py`. Журнал змін не вмикається.
6. Фабрика `make_fiscal_device_setting(**values)` у `beeone_app/tests/factories/retail.py`: за замовчуванням `provider = "emulator"`, `fiscal_number = "1" + make_tag()` (цифри), `organization` = `make("Organization")`.
7. Переклади назв полів і підписів у `uk.csv`.

## Тести
- [x] `test_doctype_fields` — DocType має поля з типами й довжинами з п. 2 (`code` Data 9, `title` Data 100 reqd, `fiscal_number` Data 20 reqd, `api_url` Data 250, `offline_limit_hours` Int, `auto_close_time` Time).
- [x] `test_provider_options` — опції `provider` дорівнюють `options("FISCAL_PROVIDER")`.
- [x] `test_password_fields_are_password_type` — `license_key` і `provider_password` мають `fieldtype == "Password"`.
- [x] `test_secret_fields_permlevel` — `license_key`, `provider_login`, `provider_password`, `kep_setting` мають `permlevel == 1`; `api_url` — `permlevel == 2`.
- [x] `test_cashier_cannot_read_secrets` — користувач з роллю «Касир» читає запис без значень `license_key` та `provider_password` (ключів немає в `doc.as_dict()` для цього користувача).
- [x] `test_cashier_cannot_write` — «Касир» отримує `PermissionError` при `save()`.
- [x] `test_manager_can_create` — «Керівник» створює запис.
- [x] `test_disabled_mirrors_deletion_mark` — `deletion_mark = 1` → після запису `disabled == 1`; зняття → `disabled == 0`.
- [x] `test_factory_creates_saved_doc` — `make_fiscal_device_setting()` повертає записаний документ з `provider == "emulator"`.
- [x] `test_desk_registered` — у `DESK` модуля розділ «Роздріб» містить `Fiscal Device Setting`.

## Поза межами
Поведінка полів — ROZ-020; перевірки — ROZ-021, ROZ-022; шифрування/маска — ROZ-023.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
