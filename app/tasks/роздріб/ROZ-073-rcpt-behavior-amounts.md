---
id: ROZ-073
title: Чек — ТЧ «Запаси»: кількість, сума, ПДВ, всього, підсумки документа
kind: behavior
docs: роздріб/чек.md
sections: Підсумки документа; Поведінка полів › ТЧ Запаси › Кількість, % знижки та Сума знижки, Сума, Ставка ПДВ / Сума ПДВ / Всього; Шапка › Сума документа, Сума ПДВ, Сума знижки
depends: ROZ-006, FND-004
files: beeone_app/retail/doctype/pos_receipt/pos_receipt_form.py, beeone_app/retail/amounts.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_073_pos_receipt_behavior_amounts.py
---

# Чек — ТЧ «Запаси»: кількість, сума, ПДВ, всього, підсумки документа

## Мета
Суми рядків і чека рахуються за формулами опису з округленням до копійки при кожній зміні.

## Що зробити
1. `beeone_app/retail/amounts.py` (використовується також Поверненням і Звітом): `row_amounts(qty, price, discount_amount, vat_rate_percent) -> {amount, vat_amount, total}` за формулами: `gross = round(qty × price, 2)`; `amount = gross − discount_amount`; `vat_amount = round(amount × rate / (100 + rate), 2)` (ціни з ПДВ, `rate` у відсотках; «Без ПДВ» → 0); `total = amount`. Округлення — «половина вгору» (`ROUND_HALF_UP`).
2. `discount_from_percent(gross, percent) -> amount` (`round(gross × percent / 100, 2)`) і `percent_from_amount(gross, amount) -> percent` (`round(amount / gross × 100, 2)`; `gross = 0` → 0).
3. `on_change("inventory.qty")` і `on_change("inventory.price")`: перераховує `discount_amount` за `discount_percent`, `amount`, `vat_amount`, `total` рядка.
4. `on_change("inventory.discount_percent")`: `discount_amount` = `discount_from_percent`; `on_change("inventory.discount_amount")`: `discount_percent` = `percent_from_amount`; далі суми рядка.
5. `on_change("inventory.vat_rate")`: `vat_amount`, `total`. Ручна зміна ставки — лише з правом «Керівник» (інакше «Змінювати ставку ПДВ у чеку може лише керівник»).
6. `totals`: `document_amount = Σ total`, `vat_amount = Σ vat_amount`, `discount_amount = Σ discount_amount` рядків; після видалення/додавання рядка, зміни картки; нумерація `idx` — послідовна з 1.
7. `recalc_vat(doc)` перераховує ставки й ПДВ усіх рядків (для ROZ-071).

## Тести
- [x] `test_amount_basic` — `qty 3`, `price 12.50`, без знижки → `amount 37.50`, `vat_amount 6.25` (20 %), `total 37.50`.
- [x] `test_amount_fractional_quantity` — `qty 0.150`, `price 120.00` → `amount 18.00`, `vat_amount 3.00`.
- [x] `test_vat_rounding` — `qty 3`, `price 33.33`, ставка 7 % → `amount 99.99`, `vat_amount 6.54`.
- [x] `test_no_vat_rate_zero_vat` — «Без ПДВ» → `vat_amount 0.00`.
- [x] `test_discount_percent_to_amount` — рядок 100.00, 10 % → `discount_amount 10.00`, `amount 90.00`, `vat_amount 15.00`.
- [x] `test_discount_amount_to_percent` — рядок 200.00, знижка 25.00 → `discount_percent 12.50`.
- [x] `test_qty_change_keeps_percent_recomputes_amount` — знижка 10 %, `qty 1→2`, ціна 100.00 → `discount_amount 20.00`, `amount 180.00`.
- [x] `test_totals_sum_rows` — рядки 37.50 (ПДВ 6.25) і 90.00 (ПДВ 15.00, знижка 10.00) → `document_amount 127.50`, `vat_amount 21.25`, `discount_amount 10.00`.
- [x] `test_remove_row_updates_totals_and_idx` — видалення першого рядка → `idx` рядка стає 1, підсумки перераховані.
- [x] `test_vat_rate_manual_change_requires_manager` — «Касир» → «Змінювати ставку ПДВ у чеку може лише керівник».
- [x] `test_totals_on_server_insert` — чек, вставлений через `insert()` з неправильним `document_amount`, отримує правильний.
- [x] `test_round_half_up` — `qty 0.5`, `price 0.05` → `qty × price = 0.025` → `amount 0.03` (половина вгору).
- [x] `test_percent_from_amount_zero_gross` — `gross 0` → `0`.

## Поза межами
Знижки за правилами — ROZ-074; оплата — ROZ-075.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
