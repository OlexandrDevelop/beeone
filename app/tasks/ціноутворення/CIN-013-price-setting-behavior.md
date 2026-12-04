---
id: CIN-013
title: Встановлення цін — поточна ціна, перерахунок і копіювання
kind: behavior
docs: ціноутворення/встановлення-цін.md
sections: Алгоритми А1–А4; Поведінка полів: ТЧ Ціни, Ціни контрагента
depends: CIN-006, CIN-004, CIN-005, FND-004
files: beeone_app/pricing/doctype/price_setting/price_setting_form.py, beeone_app/pricing/doctype/price_setting/price_setting.py
tests: beeone_app/tests/pricing/test_cin_013_setting_behavior.py
---

# Встановлення цін — поточна ціна, перерахунок і копіювання

## Мета
Реалізувати визначений behavior сценарій точно за `docs/ціноутворення/встановлення-цін.md`, без зміни затверджених полів і формул.

## Що зробити
1. `old_price` брати за ключем (вид цін/item/variant) строго до `posting_date+posting_time` без включення рухів самого документа; variant fallback пусте лише якщо для конкретної характеристики ціни немає.
2. Конвертувати одиниці `old_price = p / k_reg × conversion_factor` з точним округленням/валютою виду цін; нову ціну не підміняти поточною.
3. Операція `own_prices` відкриває ТЧ prices, `counterparty_prices` — counterparty_prices і fields counterparty/price_type; copy зберігає price, переобчислює old_price та видає новий номер.
4. «Розрахувати ціни» використовує єдину формулу з опису формування цін, при відсутності source позначає рядок, не вигадує ціну.

## Тести
- [x] `test_old_price_strictly_before_timestamp` — Ціна на 11:00 100, документ на 12:00 120, сам документ не є old_price.
- [x] `test_unit_conversion` — p=60 за 3 одиниці, коефіцієнт 2 => old_price=40.
- [x] `test_variant_fallback` — Відсутня характеристика → fallback generic без зміни currency.
- [x] `test_copy_recalculates_old` — Copy змінює номер/дату і перераховує old_price.
- [x] `test_operation_kind_visibility` — Різні види операцій відкривають тільки відповідну ТЧ.

## Критерії готовності
- Кожен наведений тест має конкретні вхідні дані, expected/actual і negative side effects; усі тести `tests` пройдені в зазначеному commit.
- Рецензент виконав повний набір тестів і підтвердив відповідність нормативним розділам `docs/`; одні лише чекбокси не означають PASS.

## Поза межами
Server validation CIN-014; history movements CIN-015.
