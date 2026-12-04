---
id: GRO-302
title: Регістр «Платіжний календар» — спільний алгоритм списання плану (FIFO за payment_date) і запит залишку плану
kind: posting
docs: гроші/регістр-платіжний-календар.md
sections: Хто пише; Типові запити
depends: GRO-005, FND-006
files: beeone_app/money/calendar.py
tests: beeone_app/tests/money/test_gro_302_payment_calendar_fifo.py
---

# Платіжний календар — списання плану FIFO

## Мета
Один спільний механізм, який документи оплати (ПКО, ВКО, надходження на рахунок, списання з рахунку, операція з карткою) і закриття замовлень використовують для зменшення плану.

## Що зробити
У `beeone_app/money/calendar.py`:
1. `calendar_expense_rows(organization, planning_document, amount_currency, amount, currency, direction, cash_flow_item=None, counterparty=None, contract=None, payment_date=None)` повертає список рядків Видатку для `Payment Calendar`:
   - залишок читається за ключем (`organization`, `direction`, `planning_document`, `currency`) по датах `payment_date`;
   - якщо `payment_date` передано і за цим ключем є додатний залишок на цю дату — списується з цієї дати;
   - решта (при неповній відповідності дати) — з найраніших дат з додатним залишком (FIFO за `payment_date`);
   - якщо додатний залишок вичерпано, а сума лишилась, залишок суми списується з найпізнішої використаної дати (виникає переплата), а якщо додатного залишку не було взагалі — з `payment_date` (або дати документа), тобто залишок плану стає від'ємним;
   - `amount` розподіляється пропорційно `amount_currency` (остання частина — залишок, сума рядків `amount` точно дорівнює вхідній).
2. `calendar_close_rows(planning_document)` — Видаток на весь додатний залишок плану документа по всіх датах (гасіння при переході замовлення в стан групи «Завершене»/«Скасоване»).
3. `calendar_plan_balance(organization, planning_document=None, date_to=None)` — залишок плану по датах і напрямах.

## Тести
Використовується фабрика `post_payment_calendar` (GRO-005); документ планування ЗП-1.
- [x] `test_exact_date_match` — план 1000.00 на 2026-03-20; оплата 1000.00 з `payment_date` 2026-03-20 → один рядок Видатку 1000.00 на 2026-03-20.
- [x] `test_fifo_two_dates` — план 400.00 на 03-10 і 600.00 на 03-25; оплата 700.00 без дати → Видаток 400.00 (03-10) і 300.00 (03-25).
- [x] `test_date_mismatch_uses_earliest` — план 400.00 на 03-10 і 600.00 на 03-25; оплата 100.00 з `payment_date` 03-18 (немає плану) → 100.00 списується з 03-10.
- [x] `test_overpayment_goes_to_last_date` — план 500.00 на 03-10; оплата 800.00 → Видаток 500.00 і 300.00, обидва на 03-10; залишок −300.00.
- [x] `test_no_plan_negative` — плану немає; оплата 200.00 з датою 03-12 → Видаток 200.00 на 03-12.
- [x] `test_amount_split_proportionally` — оплата 1000.00 USD (amount 41000.00 UAH) списується 400.00/600.00: `amount` 16400.00 і 24600.00, сума 41000.00.
- [x] `test_close_rows_clear_positive_balance` — план 300.00 (03-10) і 200.00 (03-25), `calendar_close_rows` → два Видатки, залишок 0.
- [x] `test_close_rows_skips_overpaid` — дата із залишком −50.00 не гаситься (не створює рух).
- [x] `test_direction_isolated` — план `payment` не зменшується оплатою з `direction=receipt`.
- [x] `test_plan_balance_by_date` — `calendar_plan_balance` повертає 400.00 на 03-10 і 600.00 на 03-25.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с.

## Поза межами
Виклики з документів — задачі `posting` документів; структура — GRO-005.
