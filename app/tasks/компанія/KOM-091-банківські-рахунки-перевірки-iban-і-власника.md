---
id: KOM-091
title: Банківські рахунки — перевірки запису: обов'язкові поля, власник, IBAN (mod 97, довжина UA, МФО), унікальність, діючий банк
kind: checks
docs: компанія/банківські-рахунки.md
sections: Поведінка полів › Шапка › Тип власника, Власник, Номер рахунку (IBAN), Банк, Найменування; Перевірки при записі
depends: KOM-003, KOM-008, KOM-090, FND-005, FND-009
needs: контрагенти/контрагенти.md
files: beeone_app/company/doctype/bank_account/bank_account.py, beeone_app/company/doctype/bank_account/bank_account_form.py, beeone_app/company/translations/uk.csv
tests: beeone_app/tests/company/test_kom_091_bank_account_checks.py
---

# Банківські рахунки — перевірки IBAN і власника

## Мета
Сервер не допускає рахунок без обов'язкових реквізитів, з хибним IBAN, з МФО банку, що не збігається з IBAN, з дублем у власника, з недіючим банком чи з власником не того виду.

## Що зробити
`validate` у `bank_account.py` у такому порядку, повідомлення дослівно:
1. Код унікальний — «Код „{код}“ уже використовується».
2. Обов'язкові `owner_type`, `owner`, `iban`, `bank`, `currency`, `title` — «Не заповнено поле „{поле}“» (`{поле}` — мітки «Тип власника», «Власник», «Номер рахунку (IBAN)», «Банк», «Валюта», «Найменування»).
3. Власник існує в `owner_doctype` (`Organization` для `organization`, `Counterparty` для `counterparty`) — інакше «Власник рахунку має бути {організацією/контрагентом}» (за типом).
4. IBAN (FND-009): якщо починається з `UA` — рівно 29 символів — «IBAN України має містити 29 символів»; контрольні цифри mod 97 і формат (2 літери, 2 цифри, далі латиниця/цифри) — «IBAN „{iban}“ не пройшов перевірку контрольних цифр» (Рішення: хибний формат трактується тим самим повідомленням); перед перевіркою значення нормалізується (як у KOM-090), щоб API-запис без форми теж працював.
5. Для `UA`-IBAN: символи 5–10 дорівнюють `Bank.mfo` вибраного банку — «Код банку в IBAN (МФО {мфо1}) не збігається з МФО банку „{банк}“ ({мфо2})» (`{мфо1}` — з IBAN, `{банк}` — `Bank.title`, `{мфо2}` — `Bank.mfo`); іноземні IBAN не перевіряються на МФО.
6. Унікальність `iban` у межах власника (`owner_doctype` + `owner`), крім себе — «Рахунок „{iban}“ уже існує у власника „{в}“» (`{в}` — найменування організації або контрагента). Рахунки різних власників з одним IBAN допустимі.
7. Банк діючий (`Bank.is_active = 1`) для нового рахунку чи при зміні `bank` — «Банк „{б}“ не діє»; для збереженого рахунку, у якого `bank` не змінювався, недіючий банк допустимий.
8. `@choice` (FND-005): `bank` — `is_active = 1`, `deletion_mark = 0`; `owner` для `organization` — `deletion_mark = 0`; для `counterparty` — `is_group = 0`, `deletion_mark = 0` (видимість за групами доступу контрагентів забезпечують User Permission, KOM-097/контрагенти).
9. Переклади всіх повідомлень.

## Тести
Приклад: банк «Банк Альфа» (МФО 300001), IBAN — `make_iban("300001", 1)`; контрагент — `make("Counterparty")`.
- [x] `test_required_fields` — по одному порожньому з `owner_type`, `owner`, `iban`, `bank`, `currency` → «Не заповнено поле „{мітка}“» для кожного.
- [x] `test_owner_must_exist_in_type_doctype` — `owner_type = counterparty`, `owner` = ім'я організації → «Власник рахунку має бути контрагентом».
- [x] `test_owner_organization_message` — `owner_type = organization`, `owner` = контрагент → «Власник рахунку має бути організацією».
- [x] `test_iban_valid_ua_saves` — валідний IBAN з МФО банку записується.
- [x] `test_iban_ua_wrong_length` — `UA21300001` + 10 цифр (26 символів) → «IBAN України має містити 29 символів».
- [x] `test_iban_ua_too_long` — 30 символів → те саме.
- [x] `test_iban_bad_checksum` — валідний IBAN зі зміненою контрольною цифрою → «IBAN „UA…“ не пройшов перевірку контрольних цифр».
- [x] `test_iban_bad_format_chars` — `UA21-3000…` → повідомлення про контрольні цифри.
- [x] `test_iban_normalized_on_api_insert` — IBAN з пробілами й малими літерами через `insert()` проходить і зберігається нормалізованим.
- [x] `test_iban_foreign_valid_saves` — валідний `DE89370400440532013000` записується з банком, МФО якого не збігається.
- [x] `test_iban_foreign_bad_checksum` — `DE00…` → повідомлення про контрольні цифри.
- [x] `test_mfo_mismatch_rejected` — IBAN МФО 300001, банк МФО 305299 «Банк Бета» → «Код банку в IBAN (МФО 300001) не збігається з МФО банку „Банк Бета“ (305299)».
- [x] `test_mfo_not_checked_for_foreign_iban`.
- [x] `test_unique_per_owner` — другий рахунок з тим самим IBAN в «Ромашка» → «Рахунок „UA…“ уже існує у власника „Ромашка“».
- [x] `test_same_iban_for_different_owners_ok` — той самий IBAN в організації та контрагента записується.
- [x] `test_unique_message_uses_counterparty_name` — дубль у контрагента «Покупець» → «… у власника „Покупець“».
- [x] `test_resave_same_account_ok`.
- [x] `test_inactive_bank_rejected_for_new` — банк з `is_active = 0` → «Банк „Банк Гамма“ не діє».
- [x] `test_inactive_bank_kept_for_existing` — рахунок створено при діючому банку, банк став недіючим → повторний запис без зміни банку проходить.
- [x] `test_inactive_bank_rejected_when_changed` — зміна `bank` на недіючий → «Банк … не діє».
- [x] `test_bank_choice_filter` — `choice_filters` для `bank` = `is_active 1`, `deletion_mark 0`.
- [x] `test_owner_choice_filter_counterparty` — для `counterparty` — `is_group 0`, `deletion_mark 0`; група контрагентів не вибирається.
- [x] `test_marked_owner_rejected` — новий рахунок з власником `deletion_mark = 1` → «Елемент „Ромашка“ позначено на видалення».
- [x] `test_code_unique` — «Код „00000001“ уже використовується».
- [x] `test_checks_order_length_before_checksum` — UA з 28 символами і хибною сумою → повідомлення про довжину.
- [x] `test_uk_messages` — переклади повідомлень.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.

## Поза межами
- Закриття рахунку — KOM-092; незмінність після використання, ліміт платежу — KOM-093; позначка на видалення — KOM-094; права на зміну IBAN — KOM-097.
