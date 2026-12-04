---
id: ROZ-083
title: Чек — рухи: Запаси і Запаси на складах (видаток), контроль залишків
kind: posting
docs: роздріб/чек.md
sections: Рухи по регістрах › Запаси, Запаси на складах; Перевірки (Залишок запасів)
depends: ROZ-078, ROZ-082, FND-006
needs: склад/регістр-запаси.md, склад/регістр-запаси-на-складах.md, номенклатура/набори.md, компанія/облікова-політика.md
files: beeone_app/retail/doctype/pos_receipt/pos_receipt.py, beeone_app/retail/posting_stock.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_083_pos_receipt_post_stock.py
---

# Чек — рухи: Запаси і Запаси на складах (видаток), контроль залишків

## Мета
Фіскалізований чек списує запаси зі складу каси; без дозволу каси залишок не може піти в мінус.

## Що зробити
`make_movements()` у `pos_receipt.py` (через `beeone_app/retail/posting_stock.py`), умова — статус `fiscalized` або `offline_pending`:
1. **Stock** (`Stock`): Видаток; виміри `organization`, `warehouse`, `item`, `item_variant`, `batch`; `customer_order`, `production_order` порожні; `qty = qty × conversion_factor` (базові одиниці); `amount` = собівартість: для FIFO — вартість списаних шарів (`cost_adapter.fifo_cost`), для середньої — 0 (рахується при закритті місяця). Джерело: рядки ТЧ «Запаси» з номенклатурою типу «Запас» (власні запаси).
2. **Stock In Warehouses**: Видаток; виміри `organization`, `warehouse`, `bin` (порожня), `item`, `item_variant`, `batch`; `qty`. Умова: склад каси не ордерний (`use_order_scheme = 0`; у іншому разі цей регістр чек не пише).
3. Контроль від'ємних залишків (`check_negative` на «Stock», розріз організація/склад/номенклатура/характеристика/партія): повідомлення «Недостатньо „{н}“ на складі „{с}“: залишок {x}, потрібно {y}». Не діє, якщо `allow_negative_stock` каси = 1 (залишок піде в мінус).
4. Послуги (тип «Послуга») запасів не рухають.
5. Набори — ROZ-088; рядок з нульовою кількістю не пишеться.

## Тести
- [x] `test_stock_expense_written` — рядок `qty 2` «шт», `conversion_factor 1` → у `Stock` Видаток `qty 2` по складу каси; реєстратор — чек.
- [x] `test_qty_converted_to_base_units` — одиниця «ящик» (12 шт), `qty 2` → `qty 24`.
- [x] `test_stock_in_warehouses_written_for_non_order_warehouse` — запис `Stock In Warehouses` з `bin` порожньою.
- [x] `test_stock_in_warehouses_skipped_for_order_warehouse` — `use_order_scheme = 1` → запису немає.
- [x] `test_service_item_no_stock_movement` — рядок-послуга не пише рухів.
- [x] `test_variant_and_batch_dimensions` — рухи містять `item_variant` і `batch` рядка.
- [x] `test_insufficient_stock_rejected` — залишок 1, потрібно 2 → «Недостатньо „Хліб“ на складі „Магазин Центр“: залишок 1, потрібно 2», рухів немає.
- [x] `test_exact_stock_allowed` — залишок = кількість.
- [x] `test_allow_negative_stock_register_flag` — `allow_negative_stock = 1` → проходить, залишок −1.
- [x] `test_fifo_cost_in_amount` — FIFO, шари 10×5.00 і 10×6.00, продаж 12 → `amount == 62.00`.
- [x] `test_average_method_amount_zero`.
- [x] `test_draft_and_error_receipts_write_nothing` — чернетка/`fiscal_error`/`cancelled` без рухів.
- [x] `test_offline_pending_writes_movements` — статус `offline_pending` пише рухи.

## Поза межами
Серійні номери й продажі — ROZ-084; гроші — ROZ-085; скасування — ROZ-087.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
