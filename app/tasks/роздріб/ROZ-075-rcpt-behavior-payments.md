---
id: ROZ-075
title: Чек — ТЧ «Оплата», отримано готівкою, решта
kind: behavior
docs: роздріб/чек.md
sections: Підсумки документа (решта); Поведінка полів › Шапка › Отримано готівкою від покупця / Решта; ТЧ Оплата › Вид оплати, Сума, Код авторизації / RRN / маска
depends: ROZ-073, ROZ-006
files: beeone_app/retail/doctype/pos_receipt/pos_receipt_form.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_075_pos_receipt_behavior_payments.py
---

# Чек — ТЧ «Оплата», отримано готівкою, решта

## Мета
Оплата заповнюється залишком до оплати, картка не перевищує його, решта рахується від отриманої готівки.

## Що зробити
1. `on_change("payments.payment_kind")`: нова строка — «Готівка» першою; кожен вид — не більше одного рядка (повторний вибір виду замінює суму існуючого рядка); для «Картка» `amount` = залишок до оплати (`document_amount − Σ інших оплат`); показуються `auth_code`, `rrn`, `card_mask`; `acquiring_contract` шапки підставляється з каси, якщо порожній.
2. `on_change("payments.amount")`: `amount` картки обмежується залишком до оплати (більше значення урізається до залишку); інші рядки — без обмеження; `cash_received` і `change` перераховуються.
3. `totals` (доповнення ROZ-073): `cash_payment = Σ amount рядків виду cash`; `cash_received` за замовчуванням = `cash_payment`; `change = max(0, cash_received − cash_payment)`.
4. `on_change("cash_received")`: `change` перераховується; значення, менше за `cash_payment`, зберігається, але перевірка — ROZ-079.
5. Додавання рядка після зміни рядків чека: сума першого рядка «Готівка» = залишок до оплати (поки оплата не змінена вручну).
6. Решта готівкою з картки не видається: рядок «Картка» перераховується, якщо `document_amount` зменшився нижче суми оплат.

## Тести
- [x] `test_first_payment_cash_remaining` — чек 137.50, новий рядок → `payment_kind == "cash"`, `amount == 137.50`.
- [x] `test_card_row_gets_remainder` — готівка 50.00 вже є, додано «Картка» → `amount == 87.50`.
- [x] `test_card_amount_capped` — картка 100.00 при залишку 87.50 → 87.50.
- [x] `test_one_row_per_kind` — другий вибір «Готівка» не додає рядок, а змінює існуючий.
- [x] `test_change_computed` — чек 137.50, готівка 137.50, `cash_received 200.00` → `change == 62.50`.
- [x] `test_change_with_mixed_payment` — картка 50.00, готівка 87.50, `cash_received 100.00` → `change == 12.50`.
- [x] `test_change_never_negative` — `cash_received 100`, готівка 137.50 → `change == 0.00`.
- [x] `test_cash_received_default_equals_cash_payment`.
- [x] `test_first_payment_follows_total_changes` — зміна кількості рядка чека змінює суму першої оплати.
- [x] `test_card_trimmed_when_total_drops` — картка 100.00, чек зменшено до 80.00 → картка 80.00.
- [x] `test_acquiring_contract_filled_for_card` — шапка порожня → підставлено з каси.

## Поза межами
Сума оплат = сума чека — ROZ-079.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
