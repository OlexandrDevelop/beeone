---
id: ROZ-076
title: Чек — характеристика, партія (FIFO) і серійні номери в рядках
kind: behavior
docs: роздріб/чек.md
sections: Поведінка полів › ТЧ Запаси › Характеристика, Партія; ТЧ Серійні номери
depends: ROZ-072
needs: номенклатура/характеристики.md, номенклатура/партії.md, номенклатура/серійні-номери.md, склад/регістр-запаси.md, склад/регістр-серійні-номери.md
files: beeone_app/retail/doctype/pos_receipt/pos_receipt_form.py, beeone_app/retail/stock_adapter.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_076_pos_receipt_behavior_variants.py
---

# Чек — характеристика, партія (FIFO) і серійні номери в рядках

## Мета
Для номенклатури з обліком за характеристиками, партіями чи серійними номерами рядок чека заповнюється за правилами опису.

## Що зробити
1. `beeone_app/retail/stock_adapter.py` (шар до підсистеми `склад`, у тестах підміняється): `fifo_batch(warehouse, item, variant) -> batch | None` (найстаріша партія із залишком > 0), `batches_with_stock(warehouse, item, variant)`, `serials_in_stock(warehouse, item)`, `stock_balance(warehouse, item, variant, batch) -> Decimal`.
2. `on_change("inventory.item_variant")`: `price` перераховується (ROZ-072), `batch` очищується, потім заповнюється за п. 3.
3. Партія: якщо в номенклатури ведеться облік за партіями і метод списання — FIFO, `batch` = `fifo_batch(...)` при виборі номенклатури/характеристики; інакше — вибір вручну; штрихкод партії задає `batch`.
4. `@choice("POS Receipt", "inventory.item_variant")` — характеристики вибраної номенклатури; `@choice("POS Receipt", "inventory.batch")` — партії номенклатури (і характеристики) із залишком на складі чека.
5. ТЧ «Серійні номери» видима й заповнювана лише для номенклатури з `use_serial_numbers`; `@choice("POS Receipt", "serial_numbers.serial_number")` — серійні номери вибраної номенклатури рядка (`inventory_row`) у наявності на складі чека.
6. `on_change("inventory.qty")`: якщо серійних номерів у ТЧ більше, ніж нова кількість — зайві (останні) видаляються.
7. `on_change("serial_numbers.serial_number")`: перевіряється присутність на складі (`serials_in_stock`), інакше `frappe.throw("Серійний номер „{с}“ відсутній на складі „{с2}“")`.
8. Сканування серійного номера в РМК додає рядок ТЧ (метод `add_serial(doc, inventory_row, code)`).

## Тести
- [x] `test_fifo_batch_autofilled` — партії P1 (залишок 5, старіша) і P2 (10) → `batch == "P1"`.
- [x] `test_fifo_skips_empty_batch` — P1 з нульовим залишком → `P2`.
- [x] `test_no_batch_for_items_without_batch_accounting` — `batch` порожня.
- [x] `test_variant_change_reprices_and_clears_batch` — характеристика «L» → ціна 150.00 (замість 140.00), `batch` перераховано за FIFO для «L».
- [x] `test_variant_choice_limited_to_item` — характеристика іншого товару відхиляється через `@choice`.
- [x] `test_batch_choice_only_with_stock` — партія без залишку не пропонується.
- [x] `test_serial_table_only_for_serial_items` — для звичайного товару додавання серійного номера відхиляється «Рядок {n} не потребує серійних номерів».
- [x] `test_serial_choice_in_stock_only` — номер, якого немає на складі чека, не пропонується.
- [x] `test_serial_not_in_stock_rejected` — «Серійний номер „SN-9“ відсутній на складі „Магазин Центр“».
- [x] `test_qty_decrease_trims_serials` — 3 номери, `qty 3→2` → 2 номери.
- [x] `test_add_serial_helper` — `add_serial(doc, 1, "SN-1")` додає рядок з `inventory_row == 1`.

## Поза межами
Перевірка кількості серійних номерів — ROZ-078.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
