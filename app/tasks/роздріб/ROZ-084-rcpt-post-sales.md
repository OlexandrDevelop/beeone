---
id: ROZ-084
title: Чек — рухи: Серійні номери (видаток) і Продажі (оборот)
kind: posting
docs: роздріб/чек.md
sections: Рухи по регістрах › Серійні номери, Продажі
depends: ROZ-083
needs: склад/регістр-серійні-номери.md, продажі/регістр-продажі.md
files: beeone_app/retail/doctype/pos_receipt/pos_receipt.py, beeone_app/retail/posting_sales.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_084_pos_receipt_post_sales.py
---

# Чек — рухи: Серійні номери (видаток) і Продажі (оборот)

## Мета
Чек пише продані серійні номери та оборот продажів з роздрібним покупцем, знижкою і ПДВ.

## Що зробити
Розширення `make_movements()`:
1. **Serial Numbers Stock**: Видаток; виміри `organization`, `serial_number`, `warehouse`, `bin` (порожня), `state` (проданий/виданий — значення стану «Продано» з перерахування `номенклатура`); `qty = 1`; умова: є рядки ТЧ «Серійні номери».
2. **Sales Register**: оборот (+) на кожний рядок ТЧ «Запаси» (номенклатура «Запас» або «Послуга»): `organization`, `sales_document` = чек, `counterparty`, `contract`, `customer_order` порожнє, `item`, `item_variant`, `batch`, `warehouse`, `department` порожнє, `responsible` = співробітник касира (або порожнє), `business_line`, `discount_card`, `currency`; `qty = qty × conversion_factor`; `amount = amount рядка − vat_amount` (сума без ПДВ після знижки, формула реєстру «Сума без ПДВ»; ціна включає ПДВ); `vat_amount`; `amount_currency = total` (з ПДВ); `discount_amount = discount_amount` рядка; `cost = 0` (собівартість — закриття місяця). Рішення про суперечність між описом чека («без знижки») і структурою реєстру: пишемо структуру реєстру (сума без ПДВ), знижка окремим ресурсом.
3. Умова — статуси `fiscalized`/`offline_pending`.

## Тести
- [x] `test_serial_expense_written` — 2 серійні номери → 2 рухи `qty 1`, склад чека, стан «Продано».
- [x] `test_no_serial_register_without_rows`.
- [x] `test_sales_turnover_basic` — рядок `qty 2`, `price 60.00`, 20 %, без знижки: `amount 120.00`, `vat_amount 20.00` → Sales: `qty 2`, `amount 100.00`, `vat_amount 20.00`, `amount_currency 120.00`, `discount_amount 0`, `cost 0`.
- [x] `test_sales_discount_resource` — рядок 100.00 зі знижкою 10.00 (сума 90.00, ПДВ 15.00) → `amount 75.00`, `discount_amount 10.00`, `amount_currency 90.00`.
- [x] `test_sales_dimensions` — `sales_document` = чек, `counterparty` = «Роздрібний покупець», `business_line`, `discount_card` з шапки.
- [x] `test_sales_responsible_is_cashier_employee`.
- [x] `test_sales_qty_in_base_units` — ящик×2 (12) → `qty 24`.
- [x] `test_service_written_to_sales_not_stock` — послуга пише Sales, не пише Stock.
- [x] `test_no_vat_item` — «Без ПДВ»: `amount` = сума, `vat_amount 0`.
- [x] `test_draft_writes_nothing`.

## Поза межами
Бухгалтерські проводки й ПДВ — зведена ПН та підсистема `бухоблік`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
