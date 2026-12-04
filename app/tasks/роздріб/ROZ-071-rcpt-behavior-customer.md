---
id: ROZ-071
title: Чек — поведінка полів: контрагент, договір, дисконтна картка, вид цін, оподаткування ПДВ, електронний чек
kind: behavior
docs: роздріб/чек.md
sections: Поведінка полів › Шапка › Контрагент та договір, Дисконтна картка, Вид цін, Оподаткування ПДВ, Електронний чек на
depends: ROZ-070, ROZ-073
needs: ціноутворення/дисконтні-картки.md, контрагенти/договори-контрагентів.md
files: beeone_app/retail/doctype/pos_receipt/pos_receipt_form.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_071_pos_receipt_behavior_customer.py
---

# Чек — поведінка полів: контрагент, договір, дисконтна картка, вид цін, оподаткування ПДВ, електронний чек

## Мета
Зміна контрагента, картки, виду цін чи режиму ПДВ коректно переналаштовує договір, знижки, ціни й ставки рядків.

## Що зробити
Обробники у `pos_receipt_form.py`:
1. `on_change("counterparty")`: `contract` = `main_contract` контрагента в організації (або порожньо); перераховуються знижки (`recalc_discounts`, ROZ-074).
2. `on_change("discount_card")`: якщо картка має власника (`owner_counterparty`) — `counterparty` = власник і `contract` = його основний договір (рішення опису); картку очищено — `counterparty` = `retail_customer` каси, `contract` = `retail_contract` каси; далі `recalc_discounts` і підсумки. Показ власника й відсотка — у формі.
3. `on_change("price_type")`: `recalc_prices(doc)` (ROZ-072).
4. `on_change("vat_taxation")`: «Не оподатковується ПДВ» → `vat_rate` усіх рядків = «Без ПДВ»; «Оподатковується ПДВ» → `vat_rate` рядків = ставка номенклатури; `vat_amount`/`total` перераховуються (`recalc_vat`, ROZ-073).
5. `on_change("amount_includes_vat")`: поведінки немає (у роздрібі завжди 1).
6. `on_change("receipt_email")`: поведінки немає (надсилання після фіскалізації — ROZ-080); значення за замовчуванням — основний e-mail контрагента, якщо він не «Роздрібний покупець».
7. `on_change("contract")`: поведінки немає.

## Тести
- [x] `test_counterparty_change_resets_contract` — вибір контрагента «Ромашка» → `contract` = його `main_contract`.
- [x] `test_counterparty_change_recalculates_discounts` — виклик `recalc_discounts` (мок).
- [x] `test_card_with_owner_sets_counterparty_and_contract` — картка власника «Ромашка» → `counterparty == "Ромашка"`, `contract` = його основний.
- [x] `test_card_without_owner_keeps_retail_customer` — анонімна картка: контрагент не змінюється.
- [x] `test_card_cleared_restores_retail_customer` — очищення картки → `counterparty` = `retail_customer` каси.
- [x] `test_card_change_recalculates_discounts_and_totals` — картка 5 % на рядку 100,00 → знижка 5,00, сума 95,00.
- [x] `test_price_type_change_recalculates_prices` — виклик `recalc_prices`.
- [x] `test_vat_taxation_non_taxable_sets_no_vat` — перехід до «Не оподатковується ПДВ» → всі `vat_rate == "Без ПДВ"`, `vat_amount == 0`.
- [x] `test_vat_taxation_taxable_restores_item_rates` — повернення → ставки з номенклатури (20 %), `vat_amount` для суми 120,00 = 20,00.
- [x] `test_receipt_email_default_from_owner` — контрагент-не-роздрібний з e-mail `a@b.ua` → `receipt_email == "a@b.ua"`; для роздрібного — порожнє.

## Поза межами
Обмеження вибору цих полів — ROZ-077; перевірки — ROZ-078, ROZ-079.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
