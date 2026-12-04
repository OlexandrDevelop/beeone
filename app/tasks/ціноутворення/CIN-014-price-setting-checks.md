---
id: CIN-014
title: Встановлення цін — серверні перевірки і попередження
kind: checks
docs: ціноутворення/встановлення-цін.md
sections: Перевірки при записі і проведенні; Алгоритм А3
depends: CIN-006, CIN-013, FND-005
files: beeone_app/pricing/doctype/price_setting/price_setting.py
tests: beeone_app/tests/pricing/test_cin_014_price_checks.py
---

# Встановлення цін — серверні перевірки і попередження

## Мета
Реалізувати визначений checks сценарій точно за `docs/ціноутворення/встановлення-цін.md`, без зміни затверджених полів і формул.

## Що зробити
1. Перевіряти operation_kind, date, vendor fields і належність `counterparty_price_type`; тільки активна ТЧ, price_type не dynamic/marked.
2. При проведенні є хоча б один рядок, item в кожному, price >= 0, currency/uom/variant сумісні; дубль ключа по документу відхиляти.
3. `price=0` — тільки warning, не reject. Пізніші історичні записи — warning з переліком ключів без заборони вставки документу заднім числом.
4. Message text повинен збігатися з «Перевірки при записі і проведенні»; серверна перевірка не обходиться API.

## Тести
- [x] `test_missing_vendor_fields` — Для counterparty_prices без counterparty/type помилка.
- [x] `test_wrong_table_for_operation` — ТЧ не того виду відхилено.
- [x] `test_duplicate_price_key` — Один key двічі → «Рядки {a} і {b} задають ціну для того самого вибору».
- [x] `test_negative_price_denied` — -1 → «Ціна не може бути від'ємною (рядок {n})».
- [x] `test_zero_price_warning` — 0 → warning, а проведення дозволено.
- [x] `test_later_record_warning` — Пізніший timestamp → warning, не помилка.
- [x] `test_dynamic_price_type_denied` — Динамічний вид цін не записують напряму.

## Критерії готовності
- Кожен наведений тест має конкретні вхідні дані, expected/actual і negative side effects; усі тести `tests` пройдені в зазначеному commit.
- Рецензент виконав повний набір тестів і підтвердив відповідність нормативним розділам `docs/`; одні лише чекбокси не означають PASS.

## Поза межами
Записи регістрів CIN-015.
