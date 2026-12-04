---
id: ROZ-307
title: Фіскальні пристрої — провайдер «Апаратний РРО MG (Хелп Мікро)»: поля, формування JSON чека, прийом результату
kind: integration
docs: роздріб/фіскальні-пристрої.md, роздріб/перерахування.md
sections: Провайдер «Апаратний РРО MG (Хелп Мікро)»; Адреса апарата в мережі (`device_address`); Номер оператора апарата (`device_operator`), Пароль оператора апарата (`device_password`); Програма каси (`agent_id`)
depends: ROZ-002, ROZ-020, ROZ-306
needs: 
files: beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting.json, beeone_app/retail/fiscal/mg_helpmicro.py, beeone_app/retail/fiscal/registry.py, beeone_app/retail/enums.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_307_fiscal_mg.py
---

# Фіскальні пристрої — провайдер «Апаратний РРО MG (Хелп Мікро)»: поля, формування JSON чека, прийом результату

## Мета
Провайдер `mg_helpmicro` контракту `FiscalDevice` із виконанням на клієнті: сервер формує завдання (JSON протоколу апарата) для програми каси і приймає результат.

## Що зробити
1. [x] Виконано в ROZ-306 (T-2602, рішення Team Lead від 28.11.2026): значення `mg_helpmicro` перерахування; поля `device_address`, `device_operator`, `device_password` (шифрований), `agent_id` за описом; перевірка номера оператора, адитивна ідемпотентна міграція.
2. [x] Формування: продаж `{"F":[C,S…,D…,P…]}`, повернення `{"R":…}`, внесення/видача `{"IO":…}`, копія `{"L":[]}`, X/Z — `printreport?1|0`; округлення `qty` ≤ 3, `price` ≤ 2 знаки; `code` ≤ 13 цифр (довший штрихкод — код номенклатури); ставки — за таблицею `Tax`, отриманою програмою каси; оплата карткою — `no` рядка «Картка», `rrn`.
3. [x] Прийом результату: номер чека, `pending`, фіскальні реквізити → чек; помилка апарата → «Помилка фіскалізації» з перекладом відомих помилок (папір, кришка, 24 год).
4. [x] Перевірка дубля: коментар `C` з номером чека HiveFirm.

## Тести
- [x] `test_enum_and_fields` — значення перерахування, поля, пароль шифрований.
- [x] `test_operator_range` — 0 або 100 → «Номер оператора апарата має бути від 1 до 99».
- [x] `test_sale_json` — рядки S, знижка D, оплата готівкою P, коментар C з номером чека.
- [x] `test_card_payment_json` — `no` рядка «Картка», `rrn`.
- [x] `test_return_json` — тип `R`.
- [x] `test_cash_io_json` — внесення +, видача −.
- [x] `test_rounding_and_code` — кількість 3 знаки, ціна 2; штрихкод 14 цифр → код номенклатури.
- [x] `test_tax_mapping_missing` — ставка без рядка `Tax` → «Ставку ПДВ {с} не запрограмовано в апараті».
- [x] `test_result_pending` — `pending` 1 → чек фіскалізовано, повідомлення про папір.
- [x] `test_error_translation` — помилка паперу → людський текст, оригінал у журналі.

## Поза межами
HTTP-обмін з апаратом — програма каси ROZ-308.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.

## Уточнення контракту (Team Lead, T-2604, 28.11.2026)

Серверний prepare/accept і окремий тип ClientTask реалізовано без зміни FiscalDevice beeone; точний конверт, перевірки та джерела описано в docs/роздріб/фіскальні-пристрої.md, секція «Серверний контракт MG prepare/accept». Інтеграція клієнтських викликів оплати належить T-2603, інших операцій — T-2605, локальний HTTP — ROZ-308 за рішенням Team Lead.

Додаткові перевірки затвердженого контракту:
- [x] test_prepare_does_not_submit_and_is_durable
- [x] test_accept_rejects_invalid_response
- [x] test_accept_is_idempotent_and_conflicting_replay_rejected
- [x] test_modified_document_and_foreign_task_rejected
- [x] test_manufacturer_tape_parser
- [x] test_prepare_http_context_never_reads_credentials_or_calls_transport
- [x] test_foreign_cashier_and_guest_cannot_accept
- [x] test_forged_task_attachment_is_rejected
- [x] test_ordinary_provider_still_fiscalizes

Перевірено на ревізії 70c60d40: 19 тестів PostgreSQL, без пропусків і помилок; сума тривалостей 41,144 с, максимум 6,603 с. Позначки підготовлено у гілці задачі для злиття BeeBox; розробник злиття не виконує.
