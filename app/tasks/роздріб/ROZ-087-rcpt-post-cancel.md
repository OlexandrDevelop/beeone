---
id: ROZ-087
title: Чек — скасування проведення і редагування «на місці»: що заборонено, що дозволено
kind: posting
docs: роздріб/чек.md
sections: Рухи по регістрах › Скасування проведення і повторне проведення; Перевірки (Незмінність після фіскалізації)
depends: ROZ-085, ROZ-086, ROZ-084
files: beeone_app/retail/doctype/pos_receipt/pos_receipt.py, beeone_app/retail/platform.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_087_pos_receipt_post_cancel.py
---

# Чек — скасування проведення і редагування «на місці»: що заборонено, що дозволено

## Мета
Фіскалізований чек не скасовується; у проведеному чеку редагується лише коментар; чернетки скасовуються без рухів.

## Що зробити
1. `before_cancel`: фіскалізований (`fiscalized`) і «Очікує відправки» (`offline_pending`) — заборонено: `frappe.throw("Чек фіскалізовано: зміни заборонені; оформіть повернення")`.
2. Редагування «на місці» (`POSTED_EDITABLE`): допустимі зміни — `comment`; зміна інших полів відхиляється тим самим повідомленням. Закритий період — заборонено (`check_period_lock`).
3. Чернетка / `fiscal_error` / `cancelled`: рухів немає, видалення дозволене лише для чернеток.
4. Повторне проведення (перепроведення на місці) після зміни `comment` не змінює рухів.

## Тести
- [x] `test_cancel_fiscalized_forbidden` — «Чек фіскалізовано: зміни заборонені; оформіть повернення».
- [x] `test_cancel_offline_pending_forbidden`.
- [x] `test_edit_comment_in_place_ok` — `comment` змінено, рухи ті самі (кількість і значення).
- [x] `test_edit_qty_in_place_rejected` — «Чек фіскалізовано: зміни заборонені; оформіть повернення».
- [x] `test_edit_in_closed_period_rejected`.
- [x] `test_repost_keeps_movements` — після зміни коментаря рухи по всіх регістрах ідентичні.
- [x] `test_delete_draft_allowed`.
- [x] `test_delete_fiscalized_rejected`.

## Поза межами
Виправлення помилкового чека — Повернення по чеку.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
