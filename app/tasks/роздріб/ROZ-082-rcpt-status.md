---
id: ROZ-082
title: Чек — стани і команди: Чернетка → Очікує оплати → Фіскалізовано / Очікує відправки / Помилка; Скасовано; Повернено
kind: status
docs: роздріб/чек.md
sections: Поведінка полів › Статус чека; Статуси
depends: ROZ-006, FND-007
files: beeone_app/retail/platform.py, beeone_app/retail/receipt_states.py, beeone_app/retail/doctype/pos_receipt/pos_receipt.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_082_pos_receipt_status.py
---

# Чек — стани і команди: Чернетка → Очікує оплати → Фіскалізовано / Очікує відправки / Помилка; Скасовано; Повернено

## Мета
Статус чека змінюється лише дозволеними переходами; рядки доступні для редагування лише у статусах «Чернетка» й «Очікує оплати».

## Що зробити
1. `STATUS_MACHINES["POS Receipt"]`: `draft → awaiting_payment`; `awaiting_payment → fiscalized | offline_pending | fiscal_error`; `fiscal_error → awaiting_payment`; `offline_pending → fiscalized`; `draft | awaiting_payment → cancelled`; `fiscalized → returned` (лише автоматично). Команди: «Фіскалізувати», «Повторити» (`fiscal_error`), «Скасувати чек» (`draft`, `awaiting_payment`; роль «Касир» своєї зміни), «Повернення».
2. `beeone_app/retail/receipt_states.py`: `set_status(receipt, new)` — недозволений перехід «Недозволений перехід статусу чека: {з} → {в}»; `mark_returned_if_full(receipt)` — якщо за всіма рядками чека повернено всю кількість, статус `returned` (викликає проведення повернення, ROZ-110); `rows_editable(receipt) -> bool`.
3. Вручну поле `receipt_status` змінювати не можна; єдине ручне — команда «Скасувати чек» → `cancelled` (для чернеток і «Очікує оплати»).
4. Скасований чек: рухів немає; повторно не відкривається.
5. Права: скасувати чужий чек — «Керівник»; скасувати чек із записаними рядками — з PIN керівника (ROZ-306), параметр `manager_override`.

## Тести
- [x] `test_draft_to_awaiting_payment`.
- [x] `test_awaiting_to_fiscalized_offline_pending_and_error`.
- [x] `test_error_back_to_awaiting_payment`.
- [x] `test_offline_pending_to_fiscalized`.
- [x] `test_cancel_from_draft_and_awaiting`.
- [x] `test_fiscalized_cannot_be_cancelled` — `fiscalized → cancelled` → «Недозволений перехід статусу чека: fiscalized → cancelled».
- [x] `test_cancelled_is_final` — `cancelled → draft` відхилено.
- [x] `test_direct_field_edit_rejected` — `receipt_status = "fiscalized"` вручну → «Статус чека змінюється лише командами».
- [x] `test_returned_when_fully_returned` — повернення всієї кількості обох рядків → `returned`.
- [x] `test_not_returned_when_partial` — частково → `fiscalized`.
- [x] `test_rows_editable_flags` — `draft` і `awaiting_payment` істина; інші хибні.
- [x] `test_cancel_by_other_cashier_rejected` — чужий чек, касир → «Скасувати чужий чек може лише керівник».
- [x] `test_machine_registered` — `STATUS_MACHINES["POS Receipt"]` містить 8 переходів з п. 1.

## Поза межами
Виклики провайдера — ROZ-080.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
