---
id: ROZ-050
title: Зміна РРО — поведінка полів шапки: заповнення при відкритті, залишок на початок, підсумки готівки
kind: behavior
docs: роздріб/зміна.md
sections: Підсумки документа; Поведінка полів › Шапка › Дата відкриття, Організація та торгова точка, Каса РРО, Касир, Залишок готівки на початок, Продано готівкою…, Розрахунковий залишок, Фактичний залишок, Режим, Коментар
depends: ROZ-004, ROZ-005, FND-004
files: beeone_app/retail/doctype/pos_shift/pos_shift_form.py, beeone_app/retail/doctype/pos_shift/pos_shift.js, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_050_pos_shift_behavior.py
---

# Зміна РРО — поведінка полів шапки: заповнення при відкритті, залишок на початок, підсумки готівки

## Мета
Нова зміна заповнюється з каси й регістра, а розрахункові суми готівки рахуються за формулами опису.

## Що зробити
Обробники FND-004 у `pos_shift_form.py`:
1. `on_create`: `posting_date`/`posting_time` — поточний момент (час сервера); `cashier` — поточний користувач; `shift_state = "open"`; `fiscal_mode = "online"`; `pos_register` — каса, до якої прикріплено користувача (єдина доступна), інакше порожньо.
2. `on_change("pos_register")`: `organization`, `store` — з каси; `opening_cash` — залишок регістра «Гроші в касах РРО» за (організація, каса, гривня) на момент відкриття; перераховує підсумки.
3. `totals`: `expected_cash = opening_cash + sell_cash − return_cash + service_in − service_out`; `cash_difference = counted_cash − expected_cash` (лише якщо `counted_cash` заповнено; інакше 0).
4. `on_change("counted_cash")`: перераховує `cash_difference`. При закритті початкове значення `counted_cash = expected_cash` (метод `prepare_close(doc)`).
5. `on_change` для `sell_cash`, `sell_card`, `return_cash`, `return_card`, `service_in`, `service_out`, `receipts_count`, `returns_count`, `opening_cash`: перераховує підсумки.
6. `on_copy`: копіювання зміни заборонене — «Зміну не можна скопіювати».
7. `comment` — вільний текст, окремої поведінки немає.

## Тести
- [x] `test_on_create_fills_moment_and_cashier` — дата/час = зафіксований «зараз» 2026-03-15 09:00; `cashier` = поточний користувач; `shift_state == "open"`.
- [x] `test_register_defaults_to_single_user_register` — користувач — касир однієї каси → `pos_register` заповнено.
- [x] `test_register_change_fills_org_store` — `organization`, `store` з каси.
- [x] `test_opening_cash_from_register_balance` — залишок каси 1250,00 → `opening_cash == 1250.00`.
- [x] `test_opening_cash_zero_when_no_movements`.
- [x] `test_expected_cash_formula` — `opening 1000`, `sell_cash 500`, `return_cash 50`, `service_in 200`, `service_out 300` → `expected_cash == 1350.00`.
- [x] `test_difference_formula` — `counted_cash 1340` → `cash_difference == -10.00`; `1360` → `10.00`.
- [x] `test_difference_zero_without_counted` — `counted_cash` порожнє → 0.
- [x] `test_prepare_close_defaults_counted_to_expected` — `counted_cash == expected_cash`.
- [x] `test_totals_recalculated_on_x_values` — зміна `sell_cash` з 500 на 700 → `expected_cash` +200.
- [x] `test_copy_forbidden` — «Зміну не можна скопіювати».

## Поза межами
Перевірки — ROZ-051; обмін з провайдером — ROZ-053…ROZ-055.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
