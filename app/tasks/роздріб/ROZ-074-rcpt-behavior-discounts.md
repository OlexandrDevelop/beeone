---
id: ROZ-074
title: Чек — знижки (А3): автоматичні, за дисконтною карткою, ручні; розподіл і ліміти
kind: behavior
docs: роздріб/чек.md
sections: Алгоритми › А3 Знижки; Поведінка полів › ТЧ Запаси › % знижки / Сума знижки / Автоматична знижка; Відкриті питання (знижки не сумуються)
depends: ROZ-073, ROZ-071
needs: ціноутворення/автоматичні-знижки.md, ціноутворення/дисконтні-картки.md, адміністрування/профілі-доступу.md
files: beeone_app/retail/doctype/pos_receipt/pos_receipt_form.py, beeone_app/retail/discounts.py, beeone_app/retail/pricing_adapter.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_074_pos_receipt_behavior_discounts.py
---

# Чек — знижки (А3): автоматичні, за дисконтною карткою, ручні; розподіл і ліміти

## Мета
Знижки чека застосовуються в порядку «автоматична → картка → ручна», не сумуються (діє найбільша з автоматичної й карткової), ручна обмежена правами; знижка на весь чек розподіляється по рядках.

## Що зробити
1. `pricing_adapter.get_auto_discounts(doc) -> {row_idx: (percent, auto_discount_name)}` та `card_percent(card, date) -> percent` (поточний відсоток картки, `current_percent`); у тестах підміняються.
2. `beeone_app/retail/discounts.py`: `recalc_discounts(doc)` — для кожного рядка без ручної знижки: `percent = max(auto_percent, card_percent)`; `auto_discount` = назва автоматичної знижки, якщо вона виграла (при рівності виграє автоматична), інакше порожнє; `discount_percent = percent`, `discount_amount` за ROZ-073. Рядок із ручною знижкою (поле `manual_discount` — службовий прапорець у `__dict__` рядка, не колонка БД; позначається, коли користувач сам змінив `discount_percent`/`discount_amount`) не перераховується: ручна знижка **замінює** автоматичну/карткову (рішення, найближче до 1С:УНФ).
3. `apply_document_discount(doc, percent=None, amount=None)` — знижка на весь чек: сума знижки розподіляється по рядках пропорційно сумі рядка (до знижки); округлення до копійки, залишок — на останній рядок; рядки стають «ручними».
4. Ліміти ручної знижки: роль «Касир» — до 20 %, «Керівник» — до 100 % (за відсотком на рядок). Перевищення ліміту — `frappe.throw("Знижка {x} % перевищує дозволену для вашої ролі ({y} %)")`; підтвердження PIN керівника (ROZ-306) знімає обмеження для однієї дії: параметр `manager_override=True`.
5. `auto_discount` — лише читання, вручну не вибирається (`@choice` порожній).
6. Виклики `recalc_discounts` — при зміні кількості, картки, контрагента, додаванні/видаленні рядка.

## Тести
- [x] `test_auto_discount_applied` — автоматична знижка «Акція» 8 % на рядок 100.00 → `discount_percent 8.00`, `discount_amount 8.00`, `auto_discount == "Акція"`.
- [x] `test_card_discount_applied` — картка 5 % → `discount_percent 5.00`, `auto_discount` порожнє.
- [x] `test_largest_wins_auto_over_card` — авто 8 %, картка 5 % → 8 %, `auto_discount == "Акція"`.
- [x] `test_largest_wins_card_over_auto` — авто 8 %, картка 10 % → 10 %, `auto_discount` порожнє.
- [x] `test_equal_percent_prefers_auto` — по 5 % → `auto_discount == "Акція"`.
- [x] `test_discounts_not_summed` — результат ніколи не дорівнює 13 % для 8 % + 5 %.
- [x] `test_manual_discount_replaces_auto` — ручні 3 % на рядку, де діє авто 8 % → залишається 3 %; після `recalc_discounts` не змінюється.
- [x] `test_document_discount_distributed_proportionally` — рядки 60.00 і 40.00, знижка 10.00 → 6.00 і 4.00.
- [x] `test_document_discount_remainder_on_last_row` — три рядки по 33.33, знижка 10.00 → 3.33, 3.33, 3.34.
- [x] `test_document_discount_percent` — 10 % на чек 200.00 → сума чека 180.00.
- [x] `test_cashier_limit_20_percent` — касир, 25 % → «Знижка 25 % перевищує дозволену для вашої ролі (20 %)».
- [x] `test_cashier_20_percent_allowed` — рівно 20 % проходить.
- [x] `test_manager_limit_100_percent` — «Керівник» 100 % проходить, 101 % → «Знижка 101 % перевищує дозволену для вашої ролі (100 %)».
- [x] `test_manager_override_lifts_limit` — касир із `manager_override=True`, 50 % → проходить.
- [x] `test_auto_discount_field_not_selectable` — `choice_filters(doc, "inventory.auto_discount")` порожній набір значень (поле лише читання).
- [x] `test_recalc_after_qty_change` — зміна кількості викликає перерахунок знижки.

## Поза межами
Перевірка «знижка більша за суму» — ROZ-078.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
