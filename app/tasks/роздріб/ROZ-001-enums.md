---
id: ROZ-001
title: Перерахування роздрібу: провайдер, режим мережі, статус чека, вид оплати, стан зміни, вид службової операції, вид операції чека
kind: structure
docs: роздріб/перерахування.md
sections: Провайдер фіскалізації; Режим мережі провайдера; Статус чека; Вид оплати; Стан зміни; Вид службової операції; Вид операції чека
depends: FND-001, FND-008
files: beeone_app/retail/enums.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_001_enums.py
---

# Перерахування роздрібу: провайдер, режим мережі, статус чека, вид оплати, стан зміни, вид службової операції, вид операції чека

## Мета
Усі перерахування підсистеми «роздріб» існують як Python-словники з ідентифікаторами й українськими назвами та як рядки опцій для полів `Select`; інші задачі беруть значення лише звідси.

## Що зробити
1. У `beeone_app/retail/enums.py` оголосити упорядковані списки пар `(ідентифікатор, назва)` для: `FISCAL_PROVIDER`, `FISCAL_MODE`, `RECEIPT_STATUS`, `PAYMENT_KIND`, `SHIFT_STATE`, `CASH_MOVEMENT_KIND`, `RECEIPT_KIND` (значення — у «Тестах»).
2. Функції `options(enum_name) -> str` (ідентифікатори через `\n`, для `Select.options`), `label(enum_name, value) -> str` (українська назва), `ids(enum_name) -> list[str]`; невідоме значення — `ValueError`.
3. Додати переклади назв у `beeone_app/retail/translations/uk.csv` (англійське джерело — ідентифікатор у вигляді «Checkbox», «Online», … за правилами FND-008).
4. Значення «Бонуси / сертифікат» (`bonus`) існує в переліку, але не вибирається в документах першої версії (рішення в описі): це забезпечують задачі документів, не ця.

## Тести
- [x] `test_fiscal_provider_values` — `ids("FISCAL_PROVIDER") == ["checkbox", "vchasno_kasa", "dps_prro", "emulator"]`; назви «Checkbox», «Вчасно.Каса», «ПРРО ДПС», «Емулятор».
- [x] `test_fiscal_mode_values` — `online` «Онлайн», `offline` «Офлайн».
- [x] `test_receipt_status_values` — `draft` «Чернетка», `awaiting_payment` «Очікує оплати», `fiscalized` «Фіскалізовано», `offline_pending` «Очікує відправки», `fiscal_error` «Помилка фіскалізації», `cancelled` «Скасовано», `returned` «Повернено» (рівно 7, у цьому порядку).
- [x] `test_payment_kind_values` — `cash` «Готівка», `card` «Картка», `bonus` «Бонуси / сертифікат».
- [x] `test_shift_state_values` — `open` «Відкрита», `closed` «Закрита», `closing` «Закривається», `close_error` «Помилка закриття».
- [x] `test_cash_movement_kind_values` — `service_in` «Внесення», `service_out` «Видача (інкасація)».
- [x] `test_receipt_kind_values` — `sell` «Продаж», `return` «Повернення».
- [x] `test_options_string` — `options("shift_state".upper())` == `"open\nclosed\nclosing\nclose_error"`.
- [x] `test_label_helper` — `label("SHIFT_STATE", "closing") == "Закривається"`.
- [x] `test_unknown_value_raises` — `label("SHIFT_STATE", "x")` і `options("NOPE")` кидають `ValueError`.

## Поза межами
Поля документів, що використовують ці значення, — задачі структури відповідних об'єктів; правила переходів статусів — задачі `status`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
