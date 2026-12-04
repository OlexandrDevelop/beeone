---
id: PDV-016
title: Вхідна ПН — серверні перевірки реєстрації і кредиту
kind: checks
docs: пдв/вхідна-податкова-накладна.md
sections: Алгоритми А1-А2; Перевірки при записі і проведенні; Права
depends: PDV-006, PDV-004, FND-005
files: beeone_app/vat/doctype/incoming_tax_invoice/incoming_tax_invoice.py
tests: beeone_app/tests/vat/test_pdv_016_incoming_tax_checks.py
---

# Вхідна ПН — серверні перевірки реєстрації і кредиту

## Мета
Реалізувати визначений checks за `docs/пдв/вхідна-податкова-накладна.md`, не підмінюючи версійні податкові правила або офіційні схеми припущеннями.

## Що зробити
1. На сервері перевірити VAT payer, ідентичність supplier/date/number, обов'язкові erpn_reg_number/erpn_reg_date для invoice/adjustment, унікальність зареєстрованої ПН по контрагенту+даті+номеру.
2. Для отриманого adjustment вимагати source_invoice_number, коректний знак коригування і наявну зареєстровану ПН-основу; import-митний документ не трактувати як звичайну ПН ЄРПН без окремого нормативного правила.
3. При проведенні рядки й контроль base × vat_rate, кредитна частка 0..100, наявність непокритої першої події; час податкового кредиту береться з erpn_reg_date та версійного регуляторного параметра, не hard-coded 365.
4. Точні тексти помилок з «Перевірки при записі і проведенні». Не формувати кредит до успіху checks або з необмеженої/недійсної квитанції.

## Тести
- [x] `test_non_payer_rejected` — Організація не VAT payer → «Організація „{о}“ не є платником ПДВ».
- [x] `test_missing_erpn_registration` — Invoice без номера/дати ЄРПН → «Податковий кредит можливий лише за ПН, зареєстрованою в ЄРПН».
- [x] `test_duplicate_supplier_invoice` — Той самий supplier/number/date вдруге → «ПН постачальника {н} від {д} уже зареєстрована».
- [x] `test_adjustment_needs_source` — Adjustment без ПН-основи не проходить.
- [x] `test_invalid_vat_amount_rejected` — ПДВ у рядку != база×ставка → «ПДВ у рядку {n} не відповідає базі та ставці».
- [x] `test_fully_covered_first_event` — Сума вже покрита → «За документом „{д}“ вже отримано ПН на всю суму».
- [x] `test_tax_period_from_erpn_date` — Пізня реєстрація дає період erpn_reg_date, а не invoice_date; deadline із конфіга.

## Критерії готовності
- Відповідні позитивні, негативні, concurrent/rollback assertions виконані у вказаному test file з доказом commit/exit code/expected/actual.
- Незалежний рецензент звірив source docs, реєстри, immutability та права, зберіг execution evidence. Чекбокси самі по собі не доказ.
- Регуляторні версії/XSD/API/строки не вважаються перевіреними без окремого актуального зовнішнього підтвердження.

## Поза межами
Самі рухи VAT credit/першої події — PDV-017; ERPN Gateway — ZVT-029.
