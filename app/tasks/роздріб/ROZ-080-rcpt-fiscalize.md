---
id: ROZ-080
title: Чек — фіскалізація (А4): навантаження, sell, офлайн, помилки, повтор з тим самим receipt_uid
kind: integration
docs: роздріб/чек.md
sections: Алгоритми › А4 Фіскалізація; Поведінка полів › Фіскальні поля відповіді, Режим, Електронний чек; Статуси
depends: ROZ-079, ROZ-030, ROZ-082, ROZ-053
files: beeone_app/retail/fiscalization.py, beeone_app/retail/doctype/pos_receipt/pos_receipt.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_080_pos_receipt_fiscalize.py
---

# Чек — фіскалізація (А4): навантаження, sell, офлайн, помилки, повтор з тим самим receipt_uid

## Мета
Команда «Фіскалізувати» формує навантаження, викликає `sell` провайдера і за відповіддю проводить чек, ставить «Очікує відправки» або «Помилка фіскалізації».

## Що зробити
`@frappe.whitelist() fiscalize(receipt)` у `beeone_app/retail/fiscalization.py`:
1. Попередні умови: статус `draft`/`awaiting_payment`/`fiscal_error`; усі перевірки ROZ-078/079; статус → `awaiting_payment`.
2. `build_payload(doc) -> dict`: `{"id": receipt_uid, "goods": [{"code": <код номенклатури>, "name": <назва>, "quantity": тисячні, "price": копійки (ціна одиниці до знижки), "discount": копійки (знижка рядка), "vat_group": А|Б|В|Г}], "payments": {"cash": копійки (рядок cash, без решти), "card": копійки}, "total": копійки, "created_at": ISO}`; інваріант: `round(price × quantity / 1000) − discount == amount рядка (копійки)`. Групи ПДВ — `vat_group` (ROZ-030): 20 %→А, 7 %→Б, 0 %→В, «Без ПДВ»→Г.
3. `resolve_device(register.fiscal_device).sell(payload)`; секрети не передаються й не логуються.
4. Успіх: `fiscal_code`, `fiscal_datetime`, `fiscal_qr` записуються; `posting_date`/`posting_time` = `fiscal_datetime`; статус `fiscalized`, `fiscal_mode = online`; документ проводиться (`submit`); якщо `receipt_email` заданий і провайдер підтримує (`checkbox`, `vchasno_kasa`) — `send_receipt_email`.
5. `FiscalOffline`: якщо `allow_offline` і ліміт не перевищено — `fiscal_code = local_fiscal_code(код каси, номер зміни, наступний порядковий)`, статус `offline_pending`, `fiscal_mode = offline`, проведення; якщо офлайн не дозволено — статус `fiscal_error`, `provider_message = "Немає зв'язку з сервером ПРРО"`; якщо ліміт перевищено — помилка «Офлайн-режим триває понад {n} год: з'єднайтеся з провайдером».
6. `FiscalError`: статус `fiscal_error`, `provider_message` = текст без секретів (`strip_secrets`), документ не проводиться; повтор — той самий метод із тим самим `receipt_uid`.
7. Помилка не відкочує інші документи (чернетка лишається).

## Тести
Емулятор; режим — `frappe.flags.fiscal_emulator_mode`; зміна відкрита емулятором.
- [x] `test_payload_goods_and_totals` — рядок «Хліб» `qty 2`, `price 12.50`, знижка 2.50, ставка 20 % → `{"code": "A1", "quantity": 2000, "price": 1250, "discount": 250, "vat_group": "А"}`; `total == 2250`.
- [x] `test_payload_invariant` — для кожного рядка `round(price × quantity / 1000) − discount == amount` у копійках.
- [x] `test_payload_payments_without_change` — готівка 22.50 (`cash_received 50`) + картка 0 → `payments == {"cash": 2250, "card": 0}`.
- [x] `test_payload_mixed_payments` — готівка 10.00, картка 12.50 → `{"cash": 1000, "card": 1250}`.
- [x] `test_payload_uses_receipt_uid` — `id == receipt_uid`.
- [x] `test_vat_groups_in_payload` — ставки 20, 7, 0, «Без ПДВ» → А, Б, В, Г.
- [x] `test_success_fiscalizes_and_submits` — режим `ok` → `receipt_status == "fiscalized"`, `docstatus == 1`, `fiscal_code == "EMU-0001-1-00001"`, `fiscal_qr` починається з `emulator://`.
- [x] `test_success_sets_posting_moment_from_fiscal_datetime`.
- [x] `test_error_sets_fiscal_error_and_not_submitted` — режим `error` → `fiscal_error`, `docstatus == 0`, `provider_message` непорожнє.
- [x] `test_error_message_has_no_secrets` — повідомлення з ключем → `***`.
- [x] `test_retry_after_error_uses_same_uid` — другий виклик після `fiscal_error` передає той самий `id`; успіх → `fiscalized`.
- [x] `test_offline_allowed_gives_pending` — режим `offline`, `allow_offline = 1` → `offline_pending`, `fiscal_mode == "offline"`, `fiscal_code == "OFF-000000001-ЗМ-0001-00001"` (за кодами фабрик), `docstatus == 1`.
- [x] `test_offline_not_allowed_gives_error_status` — `allow_offline = 0` → `fiscal_error`, «Немає зв'язку з сервером ПРРО».
- [x] `test_offline_over_limit_rejected` — найстаріший `offline_pending` 37 год тому → «Офлайн-режим триває понад 36 год: з'єднайтеся з провайдером».
- [x] `test_email_sent_for_supporting_provider` — провайдер-заглушка `checkbox` з `send_receipt_email` викликається з `receipt_email`.
- [x] `test_email_not_sent_for_dps` — для `dps_prro` виклику немає.
- [x] `test_other_documents_untouched_on_error` — другий чернетковий чек лишається чернеткою.

## Поза межами
Відправлення офлайн-чеків — ROZ-081; рухи — ROZ-083…ROZ-086.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
