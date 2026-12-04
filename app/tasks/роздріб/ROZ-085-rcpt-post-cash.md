---
id: ROZ-085
title: Чек — рухи: Гроші в касах РРО (прихід) і Розрахунки з еквайрерами (прихід)
kind: posting
docs: роздріб/чек.md
sections: Рухи по регістрах › Гроші в касах РРО, Розрахунки з еквайрерами
depends: ROZ-083, ROZ-005
needs: гроші/регістр-розрахунки-з-еквайрерами.md, гроші/еквайрингові-договори.md
files: beeone_app/retail/doctype/pos_receipt/pos_receipt.py, beeone_app/retail/posting_cash.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_085_pos_receipt_post_cash.py
---

# Чек — рухи: Гроші в касах РРО (прихід) і Розрахунки з еквайрерами (прихід)

## Мета
Чек збільшує залишок готівки каси РРО (без решти) і борг еквайрера за карткою.

## Що зробити
Розширення `make_movements()`:
1. **POS Cash Register**: Прихід; `organization`, `pos_register`, `currency` (гривня), `shift`; `amount = готівкова оплата − change`... точніше: `amount` = сума рядка оплати `cash` (оплата в ТЧ вже без решти; решта не віднімається вдруге); `movement_kind = sale`. Умова: є оплата готівкою.
2. **Acquiring Settlements**: Прихід; `organization`, `acquiring_terminal` = `acquiring_contract` чека, `currency`, `settlement_document` = чек; `amount_currency = amount` = сума рядка оплати `card`; `commission_currency` не пишеться. Умова: є оплата карткою.
3. Умова — статуси `fiscalized`/`offline_pending`.
4. Контролю від'ємних залишків для приходу немає.

## Тести
- [x] `test_cash_receipt_written` — готівка 137.50 (`cash_received 200`, решта 62.50) → Прихід `137.50`, `movement_kind == "sale"`, `shift` = зміна чека.
- [x] `test_change_not_subtracted_twice` — запис дорівнює рядку оплати, а не `cash_received`.
- [x] `test_no_cash_row_without_cash_payment` — лише картка → у «POS Cash Register» нічого.
- [x] `test_acquiring_written_for_card` — картка 50.00 → Прихід у «Acquiring Settlements» `50.00`, `settlement_document` = чек.
- [x] `test_mixed_payment_writes_both` — готівка 87.50 + картка 50.00 → обидва регістри.
- [x] `test_acquiring_dimension_from_receipt_contract`.
- [x] `test_register_balance_increases` — залишок каси перед 100.00, після 237.50.
- [x] `test_draft_writes_nothing`.
- [x] `test_offline_pending_writes_cash`.

## Поза межами
Повернення — ROZ-112.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
