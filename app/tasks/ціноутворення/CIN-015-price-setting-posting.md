---
id: CIN-015
title: Встановлення цін — історичні рухи й unpost/repost
kind: posting
docs: ціноутворення/встановлення-цін.md
sections: Рухи по регістрах; Скасування проведення і повторне проведення
depends: CIN-006, CIN-004, CIN-005, CIN-014, FND-006
files: beeone_app/pricing/doctype/price_setting/price_setting.py
tests: beeone_app/tests/pricing/test_cin_015_price_posting.py
---

# Встановлення цін — історичні рухи й unpost/repost

## Мета
Реалізувати визначений posting сценарій точно за `docs/ціноутворення/встановлення-цін.md`, без зміни затверджених полів і формул.

## Що зробити
1. `own_prices` формує по одному запису на рядок у регістр власних цін із повним ключем, `period = posting_date+posting_time`, unit/currency, recorder; `counterparty_prices` пише тільки відповідний регістр.
2. Включати нульові та незмінені ціни як історичний запис; не змінювати вже створені замовлення/накладні.
3. Unpost видаляє рівно всі рухи цього документа, історичний predecessor знову діє; repost/posted_edit атомарно замінює записи, не переписує `old_price`.
4. Прямий запис у регістри цін поза `Price Setting` заборонено (включно API/import).

## Тести
- [x] `test_own_price_register` — 2 рядки -> 2 історичні записи з точним period.
- [x] `test_vendor_price_register` — Vendor lines не потрапляють у власний регістр цін.
- [x] `test_unpost_returns_previous_price` — Скасування ціни 120 повертає попередню 100 на date slice.
- [x] `test_repost_no_duplicate` — Повторення двічі не створює два записи.
- [x] `test_existing_orders_unmodified` — Вже створене замовлення не змінюється при історичній ціні.
- [x] `test_direct_write_denied` — Спроба прямого запису ціни без Price Setting відхиляється.

## Критерії готовності
- Кожен наведений тест має конкретні вхідні дані, expected/actual і negative side effects; усі тести `tests` пройдені в зазначеному commit.
- Рецензент виконав повний набір тестів і підтвердив відповідність нормативним розділам `docs/`; одні лише чекбокси не означають PASS.

## Поза межами
Перерахунок поведінки CIN-013.
