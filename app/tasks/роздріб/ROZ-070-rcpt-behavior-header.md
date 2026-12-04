---
id: ROZ-070
title: Чек — поведінка шапки: заповнення нового чека, зміна каси, копіювання
kind: behavior
docs: роздріб/чек.md
sections: Поведінка полів › Шапка › Номер та ідентифікатор, Дата, Організація і торгова точка, Каса РРО, Зміна, Склад, Касир, Статус чека, Валюта, Напрям діяльності, Еквайрингова угода
depends: ROZ-006, ROZ-003, FND-004
needs: компанія/облікова-політика.md, компанія/налаштування-користувачів.md
files: beeone_app/retail/doctype/pos_receipt/pos_receipt_form.py, beeone_app/retail/doctype/pos_receipt/pos_receipt.js, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_070_pos_receipt_behavior_header.py
---

# Чек — поведінка шапки: заповнення нового чека, зміна каси, копіювання

## Мета
Новий чек сам заповнюється з каси й відкритої зміни касира; зміна каси перезаповнює залежні поля; копія отримує нові ідентифікатори й порожні фіскальні поля.

## Що зробити
Обробники FND-004 у `pos_receipt_form.py`:
1. `on_create`: `posting_date`/`posting_time` — поточний момент; `receipt_uid` — новий `uuid4` (36 символів); `cashier` — поточний користувач; `receipt_status = "draft"`; `fiscal_mode = "online"`; `currency` — гривня; `amount_includes_vat = 1`; `pos_register` — каса відкритої зміни касира (якщо одна); решта полів — функція `fill_from_register(doc)` (п. 2).
2. `fill_from_register(doc)`: `organization`, `store`, `warehouse`, `price_type`, `acquiring_contract`, `counterparty` (= `retail_customer` каси), `contract` (= `retail_contract`), `business_line` — з каси; `shift` — відкрита зміна цієї каси (немає — залишається порожнім, помилка при записі — ROZ-078); `vat_taxation` — за обліковою політикою на дату: платник ПДВ — «Оподатковується ПДВ», інакше — «Не оподатковується ПДВ».
3. `on_change("pos_register")`: викликає `fill_from_register`, перераховує ціни рядків (ROZ-072 `recalc_prices`).
4. `on_change("shift")`, `on_change("cashier")`, `on_change("organization")`, `on_change("store")`, `on_change("warehouse")`, `on_change("currency")`, `on_change("business_line")`, `on_change("acquiring_contract")`, `on_change("receipt_status")`, `on_change("fiscal_*")`: поведінки немає (поля лише читання; змінюються програмою).
5. `on_copy`: нові `name` і `receipt_uid`; дата й час — поточні; `receipt_status = "draft"`, `fiscal_mode = "online"`; очищуються `fiscal_code`, `fiscal_datetime`, `fiscal_qr`, `provider_message`, `cash_received`, `change`, `retail_report`; `shift` — поточна відкрита зміна каси; ТЧ «Запаси» копіюються без серійних номерів і оплат; `pos_register`, `discount_card` — з оригіналу.
6. Підсумки (`totals`) викликаються після кожної зміни — реалізація ROZ-073.

## Тести
- [x] `test_on_create_basic_fields` — `receipt_status == "draft"`, `fiscal_mode == "online"`, `currency == "UAH"`, `amount_includes_vat == 1`, `cashier` = поточний користувач, дата й час = зафіксований «зараз».
- [x] `test_receipt_uid_is_uuid` — `len(receipt_uid) == 36`; два нові чеки мають різні `receipt_uid`.
- [x] `test_fill_from_register` — з каси скопійовані `organization`, `store`, `warehouse`, `price_type`, `acquiring_contract`, `business_line`; `counterparty` = «Роздрібний покупець», `contract` = договір каси.
- [x] `test_shift_is_open_shift_of_register` — є відкрита зміна → `shift` = вона.
- [x] `test_no_open_shift_leaves_shift_empty` — зміни немає → `shift` порожнє.
- [x] `test_vat_taxation_payer` — платник ПДВ на дату → «Оподатковується ПДВ»; неплатник → «Не оподатковується ПДВ».
- [x] `test_register_change_refills_dependents` — зміна каси на іншу змінює `warehouse`, `price_type`, `shift`.
- [x] `test_register_change_recalculates_prices` — виклик `recalc_prices` (мок) один раз.
- [x] `test_copy_resets_fiscal_fields` — після `copy` порожні `fiscal_code`, `fiscal_qr`, `cash_received`; `receipt_status == "draft"`; новий `receipt_uid`; `discount_card` збережено.
- [x] `test_copy_keeps_rows_without_serials_and_payments` — рядки скопійовано, `serial_numbers` і `payments` порожні.
- [x] `test_copy_uses_current_shift_and_moment`.

## Поза межами
Контрагент, картка, ціни, ПДВ-режим — ROZ-071; рядки — ROZ-072…ROZ-076.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
