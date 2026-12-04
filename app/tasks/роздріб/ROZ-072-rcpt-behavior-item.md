---
id: ROZ-072
title: Чек — ТЧ «Запаси»: вибір номенклатури, одиниця, ціна за видом цін, штрихкод (А1, А2)
kind: behavior
docs: роздріб/чек.md
sections: Алгоритми › А1 Додавання за штрихкодом, А2 Ціна рядка; Поведінка полів › ТЧ Запаси › № , Номенклатура, Штрихкод, Одиниця виміру, Ціна
depends: ROZ-070, ROZ-073
needs: номенклатура/штрихкоди.md, номенклатура/номенклатура.md, номенклатура/одиниці-виміру.md, ціноутворення/ціни-номенклатури.md, номенклатура/ставки-пдв.md
files: beeone_app/retail/doctype/pos_receipt/pos_receipt_form.py, beeone_app/retail/pricing_adapter.py, beeone_app/retail/barcodes.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_072_pos_receipt_behavior_item.py
---

# Чек — ТЧ «Запаси»: вибір номенклатури, одиниця, ціна за видом цін, штрихкод (А1, А2)

## Мета
Рядок чека заповнюється при виборі товару або скануванні штрихкоду: одиниця, ціна з прайсу за видом цін каси, ставка ПДВ; ваговий штрихкод дає кількість.

## Що зробити
1. `beeone_app/retail/pricing_adapter.py` (тонкий шар до підсистеми `ціноутворення`; у тестах підміняється): `get_price(price_type, item, variant, uom, date) -> Decimal | None` — ціна з ПДВ за алгоритмом `ціноутворення/ціни-номенклатури.md` (якщо для одиниці немає — ціна базової одиниці × `conversion_factor`; ціни немає — `None`).
2. `beeone_app/retail/barcodes.py`: `parse_barcode(code) -> {item, item_variant, uom, qty}`: пошук у `Item Barcode`; ваговий EAN-13 (префікс `20`…`29`, 5 цифр коду, 5 цифр ваги в грамах, контрольна цифра): товар шукається за першими 7 цифрами, `qty = грами / 1000`; контрольна цифра перевіряється за EAN-13; не знайдено або контрольна цифра невірна — `frappe.throw("Штрихкод {к} не знайдено")`.
3. `add_by_barcode(doc, code, qty=1)` (А1): додає рядок або збільшує кількість у наявному, якщо збігаються номенклатура, характеристика, одиниця й ціна, немає серійних номерів і ручної знижки; у іншому разі — новий рядок. Ціну рядка бере `get_price`; відсутня — рядок не додається: `frappe.throw("Для „{н}“ не задано ціну (вид цін „{в}“)")`.
4. `on_change("inventory.item")`: `uom` та `conversion_factor` — одиниця за замовчуванням номенклатури (або одиниця штрихкоду); `item_variant`, `batch` очищаються; `price` — `get_price`; `vat_rate` — ставка номенклатури (при «Не оподатковується ПДВ» — «Без ПДВ»); `qty = 1`, якщо порожня; `barcode` — основний штрихкод номенклатури; перерахунок знижок, сум і підсумків.
5. `on_change("inventory.barcode")`: повторне заповнення `item`, `item_variant`, `uom` за штрихкодом.
6. `on_change("inventory.uom")`: `conversion_factor`, `price` для нової одиниці (кількість не змінюється).
7. `on_change("inventory.price")`: суми, ПДВ, підсумки; змінити ціну вручну може лише користувач з правом «Зміна цін» (`change_prices`) — інакше помилка «Змінювати ціну в чеку може лише керівник».
8. `recalc_prices(doc)`: усі рядки отримують `price` за `get_price` для виду цін чека й `uom`, потім суми.

## Тести
`pricing_adapter.get_price` підміняється таблицею цін: Хліб 12.50, Молоко 38.00 (за «шт»), Молоко «ящик» (12 шт) 420.00.
- [x] `test_item_selection_fills_row` — вибір «Хліб» → `uom == "шт"`, `conversion_factor == 1`, `price == 12.50`, `vat_rate` = 20 %, `qty == 1`.
- [x] `test_item_selection_clears_variant_and_batch`.
- [x] `test_item_without_price_rejected` — «Для „Сік“ не задано ціну (вид цін „Роздрібна“)».
- [x] `test_uom_change_reprices` — «Молоко», одиниця «ящик» → `price == 420.00`, `qty` не змінилась.
- [x] `test_uom_without_own_price_uses_base_times_factor` — одиниці «упаковка» (6 шт) без власної ціни → `price == 228.00` (38.00 × 6).
- [x] `test_add_by_barcode_adds_row` — штрихкод «4820000000011» → рядок «Хліб», `qty == 1`, `barcode` заповнено.
- [x] `test_second_scan_increments_qty` — повторне сканування → один рядок, `qty == 2`.
- [x] `test_scan_with_different_price_adds_new_row` — наявний рядок має змінену ціну → новий рядок.
- [x] `test_unknown_barcode` — «Штрихкод 999 не знайдено».
- [x] `test_weight_barcode_gives_quantity` — «2012345001503» (код 12345, 150 г, контрольна 3), «Сир ваговий» 120.00/кг → `qty == 0.150`, сума 18.00.
- [x] `test_weight_barcode_bad_check_digit` — «2012345001504» → «Штрихкод 2012345001504 не знайдено».
- [x] `test_barcode_field_change_refills_row` — зміна `barcode` на штрихкод «Молока» перезаповнює `item`.
- [x] `test_recalc_prices_for_all_rows` — зміна виду цін перераховує кожен рядок.
- [x] `test_manual_price_requires_right` — «Касир» змінює `price` → «Змінювати ціну в чеку може лише керівник»; «Керівник» (право `change_prices`) — успішно.
- [x] `test_item_vat_non_taxable_gives_no_vat` — чек з «Не оподатковується ПДВ» → `vat_rate == "Без ПДВ"`.

## Поза межами
Кількість, суми, знижки — ROZ-073, ROZ-074.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
