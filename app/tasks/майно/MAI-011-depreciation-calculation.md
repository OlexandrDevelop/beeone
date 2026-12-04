---
id: MAI-011
title: Амортизація — алгоритми нарахування по місяцях
kind: behavior
docs: майно/нарахування-амортизації.md
sections: Алгоритми А1-А2; Поведінка полів: ТЧ Майно
depends: MAI-006, MAI-003, MAI-004, FND-004
files: beeone_app/assets/doctype/depreciation/depreciation_form.py, beeone_app/assets/doctype/depreciation/depreciation.py
tests: beeone_app/tests/assets/test_mai_011_depreciation_methods.py
---

# Амортизація — алгоритми нарахування по місяцях

## Мета
Реалізувати визначений behavior сценарій точно за `docs/майно/нарахування-амортизації.md`, без зміни затверджених полів і формул.

## Що зробити
1. Нарахувати лише діючі активи, введені до початку period_month, залишок вищий за liquidation value, method != none.
2. Для straight_line/reducing_balance/accelerated_reducing/cumulative/production/once_100/once_50_50/none відтворити формули А2 з Decimal/currency округленням і поточними asset state/parameters.
3. Жоден amount > residual_before−liquidation_value; останній місяць коригує залишок; `once_50_50` другу половину обробляє акт вибуття, не ще одна місячна амортизація.
4. Табличні рядки із asset/department/method/cost/accumulated/amount формуються за регістром на початок місяця, не довільним ручним підсумком.

## Тести
- [x] `test_commission_next_month_only` — Введення 14 травня не амортизується у травні, починається червень.
- [x] `test_straight_line` — C=1200,L=0,T=12 => 100.00.
- [x] `test_production_method` — C=1000,L=100,volume=10,total=100 => 90.00.
- [x] `test_none_method_zero` — No depreciation => 0.
- [x] `test_last_month_cap` — Residual 51,L=50 -> максимум 1.
- [x] `test_once_50_50_second_half_on_disposal` — Друга половина не нараховується в наступному місяці.
- [x] `test_reducing_methods_reference_vectors` — Зменшуваний/прискорений/кумулятивний — точні golden fixtures і capped rounding.

## Критерії готовності
- Кожен наведений тест має конкретні вхідні дані, expected/actual і negative side effects; усі тести `tests` пройдені в зазначеному commit.
- Рецензент виконав повний набір тестів і підтвердив відповідність нормативним розділам `docs/`; одні лише чекбокси не означають PASS.

## Поза межами
Права, дублікати MAI-012; postings MAI-013. Статус технічного розрахунку не є нормативним аудитом НП(С)БО.
