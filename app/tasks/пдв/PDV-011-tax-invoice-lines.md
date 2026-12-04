---
id: PDV-011
title: Податкова накладна — рядки, ставки і підсумки
kind: behavior
docs: пдв/податкова-накладна.md
sections: Підсумки документа; Поведінка полів: ТЧ Рядки, ТЧ Основи; Алгоритми А3-А4а
depends: PDV-005, PDV-010, FND-004
files: beeone_app/vat/doctype/tax_invoice/tax_invoice_form.py, beeone_app/vat/doctype/tax_invoice/tax_invoice.py
tests: beeone_app/tests/vat/test_pdv_011_invoice_lines.py
---

# Податкова накладна — рядки, ставки і підсумки

## Мета
Реалізувати один визначений сценарій за «Підсумки документа; Поведінка полів: ТЧ Рядки, ТЧ Основи; Алгоритми А3-А4а» у `docs/пдв/податкова-накладна.md` без змін нормативних ідентифікаторів, інших модулів та невизначених технічних рішень.

## Що зробити
1. Shipment: `base = round(qty*price,2)`, `vat_amount=round(base*rate/100,2)`, `total=base+vat`; нульова/без ПДВ ставка => 0 VAT.
2. Advance: за сумою з ПДВ обчислити VAT частку rate/(100+rate), base=total−VAT; не залишати qty/price попереднього shipment.
3. `item` змінює `item_description`, `uktzed_code`, `uom`, `vat_rate`; код УКТЗЕД має належну довжину залежно від виду операції, коди послуг — DKPP.
4. Summary: групувати `bases` за ставкою та пільгою, `item` приховати, total_base/total_vat/total_amount = сума вже округлених рядків; ніяких float drift.

## Тести
- [x] `test_shipment_line_rounding_and_totals` — 3 од. × 10.01 та ставка 20% дають розрахунки рядків із Decimal(2) і відповідний підсумок.
- [x] `test_advance_vat_inside_amount` — 120.00 із ставкою 20% => база 100.00, ПДВ 20.00.
- [x] `test_zero_and_exempt_vat` — Нульова/без ПДВ ставка => vat_amount 0, а для Без ПДВ потрібен exemption_code у PDV-012.
- [x] `test_summary_rate_and_exemption_grouping` — Декілька bases групуються за парою ставка/код пільги.
- [x] `test_item_fill_code_and_uom` — Зміна item підтягує УКТЗЕД/ДКПП і класифікатор одиниць.
- [x] `test_totals_after_delete_and_copy` — Додавання/видалення/копія рядка перераховує суми без stale aggregate.

## Критерії готовності
- Усі тести зазначеного файлу `tests` фактично зелені; позначка `[x]` без результату запуску не є доказом.
- Кожне правило має позитивний і негативний тест; не змінювати назви полів, податкові схеми та права без погодженої зміни `docs/`.
- Перевірка в повному наборі `dev/test-all.sh` виконується рецензентом; незалежний review і зафіксований commit є обов'язковими.

## Поза межами
Checks server PDV-012; posting PDV-013; XML PDV-014.
