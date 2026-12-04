---
id: PDV-017
title: Вхідна ПН — проведення податкового кредиту та undo
kind: posting
docs: пдв/вхідна-податкова-накладна.md
sections: Рухи по регістрах; Скасування проведення і повторне проведення
depends: PDV-006, PDV-016, PDV-004, PDV-002, FND-006
files: beeone_app/vat/doctype/incoming_tax_invoice/incoming_tax_invoice.py
tests: beeone_app/tests/vat/test_pdv_017_incoming_vat_posting.py
---

# Вхідна ПН — проведення податкового кредиту та undo

## Мета
Реалізувати визначений posting за `docs/пдв/вхідна-податкова-накладна.md`, не підмінюючи версійні податкові правила або офіційні схеми припущеннями.

## Що зробити
1. При проведенні формувати за кожним рядком оборот VAT Credit у періоді місяця erpn_reg_date, із правильними organization/counterparty/rate/credit_kind та окремо credit VAT і VAT без права.
2. При credit_kind Full: кредит=VAT; Proportional: VAT×credit_share/100; No-right: кредит=0 і без права вся VAT. За adjustment значення зі знаком, за допустимим документом import — тільки затверджений окремий податковий профіль.
3. Витрата регістра першої події «Отримані» зменшує непокриту суму одноразово. Бухгалтерські Дт641/Кт644 — лише у відповідному бухгалтерському модулі, не дублюються в VAT.
4. Unpost/repost/posted_edit атомарні й ідемпотентні, блокуються після поданої декларації або закритого періоду, без мовчазного зміщення періоду кредиту.

## Тести
- [x] `test_registered_full_credit` — База=100, VAT=20, Full → credit 20 у місяці erpn_reg_date.
- [x] `test_proportional_credit_split` — VAT=20 і share=50% → credit=10, no_right=10.
- [x] `test_no_right_zero_credit` — VAT=20 No-right → credit=0, no_right=20.
- [x] `test_adjustment_negative_sign` — Коригування -5 кредиту не створює позитивного дубля.
- [x] `test_first_event_once` — Два одночасні submit не витрачають один залишок двічі.
- [x] `test_cancel_and_repost_idempotent` — Unpost/repost обороти відновлюють без дубля.
- [x] `test_submitted_return_locks_cancel` — Після декларації «Подано» credit-period cannot be changed/unposted.
- [x] `test_no_accounting_duplication` — VAT module не створює Дт641/Кт644 дубльовано.

## Критерії готовності
- Відповідні позитивні, негативні, concurrent/rollback assertions виконані у вказаному test file з доказом commit/exit code/expected/actual.
- Незалежний рецензент звірив source docs, реєстри, immutability та права, зберіг execution evidence. Чекбокси самі по собі не доказ.
- Регуляторні версії/XSD/API/строки не вважаються перевіреними без окремого актуального зовнішнього підтвердження.

## Поза межами
Декларація обчислюється ZVT-024; бухоблік пише окрема BUH task.
