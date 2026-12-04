---
id: CIN-016
title: Автоматичні знижки — єдиний механізм застосування
kind: behavior
docs: ціноутворення/автоматичні-знижки.md
sections: Алгоритм застосування знижок; Права
depends: CIN-008, CIN-001, FND-004
files: beeone_app/pricing/discount_engine.py
tests: beeone_app/tests/pricing/test_cin_016_auto_discounts.py
---

# Автоматичні знижки — єдиний механізм застосування

## Мета
Реалізувати визначений behavior сценарій точно за `docs/ціноутворення/автоматичні-знижки.md`, без зміни затверджених полів і формул.

## Що зробити
1. Застосовувати лише active discount у даті/дні/часі; умови `conditions_match` (all/any), сума до автоматичних знижок, quantity у базових одиницях, segment/card type.
2. Визначити scope: all_items або listed_items за item/group/variant. Percent ставити напряму, fixed amount розподіляти пропорційно з залишком копійок на останньому рядку.
3. Сумісність ручна/card/automatic за `discount_apply_method`: max, sum capped 100, sequential = 1−Π(1−p/100) у нормативному порядку.
4. Застосувати обчислену знижку і `auto_discount_detail` без дублів при повторному виклику; server-side навіть без UI.

## Тести
- [x] `test_schedule_and_date` — П'ятниця 18:00 в інтервалі застосовується; інший день не застосовується.
- [x] `test_match_all_vs_any` — Умови кількість+segment коректно по all/any.
- [x] `test_scope_group_variant` — Знижка на категорію не зачіпає чужий variant.
- [x] `test_fixed_amount_allocation` — 50 грн на 2 рядки — пропорційно з точним penny remainder.
- [x] `test_max_sum_and_sequential` — 10%+20%: max20, sum30, sequential28%.
- [x] `test_disabled_never_applies` — disabled discount і відсутній feature flag пропускаються.
- [x] `test_idempotent_detail` — Повторний виклик не додає ще 10%.

## Критерії готовності
- Кожен наведений тест має конкретні вхідні дані, expected/actual і negative side effects; усі тести `tests` пройдені в зазначеному commit.
- Рецензент виконав повний набір тестів і підтвердив відповідність нормативним розділам `docs/`; одні лише чекбокси не означають PASS.

## Поза межами
Запис у конкретні таблиці документів продажу — задача їхніх власників; залежить від integration tests.
