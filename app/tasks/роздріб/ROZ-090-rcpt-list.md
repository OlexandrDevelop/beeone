---
id: ROZ-090
title: Чек — форма списку, швидкі відбори, права і RLS
kind: list
docs: роздріб/чек.md
sections: Форми; Права
depends: ROZ-006, ROZ-082
files: beeone_app/retail/doctype/pos_receipt/pos_receipt_list.js, beeone_app/retail/doctype/pos_receipt/pos_receipt.js, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_090_pos_receipt_list.py
---

# Чек — форма списку, швидкі відбори, права і RLS

## Мета
Список чеків показує потрібні колонки й швидкі відбори; касир бачить лише чеки своєї зміни/каси.

## Що зробити
1. Колонки: Дата, № чека, Каса РРО, Касир, Сума, Статус, Фіскальний код; відбори — зміна, каса, статус; швидкі відбори «Очікує відправки» (`offline_pending`), «Помилка» (`fiscal_error`).
2. Індикатори статусу списку: кольори за статусом (`fiscalized` зелений, `offline_pending` помаранчевий, `fiscal_error` червоний, `cancelled` сірий).
3. Форма: шапка, ТЧ «Запаси», «Оплата», «Серійні номери»; команди «Фіскалізувати», «Повторити», «Скасувати», «Повернення», «Друк».
4. Права/RLS: «Касир» — створює, проводить, скасовує чернетки своєї зміни, чужі не бачить (за касою); «Керівник» — зміна цін, знижки понад ліміт, довведення; «Бухгалтер» — читання.

## Тести
- [x] `test_list_columns` — сім колонок.
- [x] `test_quick_filter_pending` — лише `offline_pending`.
- [x] `test_quick_filter_error` — лише `fiscal_error`.
- [x] `test_status_indicators` — карта «статус → колір».
- [x] `test_cashier_sees_own_register_only`.
- [x] `test_cashier_cannot_read_others_receipts` — чужий чек → `PermissionError`.
- [x] `test_accountant_read_only`.
- [x] `test_manager_sees_all`.
- [x] `test_form_commands_by_status` — для `fiscal_error` є «Повторити»; для `fiscalized` — «Повернення», «Друк».

## Поза межами
Права на зміну цін — ROZ-072.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
