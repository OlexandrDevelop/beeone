---
id: ROZ-300
title: Журнал дій каси — структура POS Event Log, перерахування, метод прийому подій, маскування
kind: structure
docs: роздріб/журнал-дій-каси.md
sections: Призначення; Структура; Хто пише; Маскування; Права
depends: ROZ-001, ROZ-003, ROZ-004, ROZ-006, ROZ-002, FND-007, FND-008
needs: компанія/користувачі.md
files: beeone_app/retail/doctype/pos_event_log/pos_event_log.json, beeone_app/retail/doctype/pos_event_log/pos_event_log.py, beeone_app/retail/pos_log.py, beeone_app/retail/enums.py, beeone_app/retail/platform.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_300_pos_event_log.py
---

# Журнал дій каси — структура POS Event Log, перерахування, метод прийому подій, маскування

## Мета
Серверний журнал POS Event Log за описом: структура, перерахування «Джерело події каси» і «Рівень події», метод `beeone_app.retail.pos_log.write(events)` і серверний помічник `log_event(...)` для методів РМК; маскування секретів; записи не змінюються.

## Що зробити
1. DocType `POS Event Log` з полями розділу «Структура» (індекси за описом); записи лише додаються: зміна й видалення — помилка «Записи журналу дій каси не змінюються» (крім фонового очищення).
2. Перерахування `pos_event_source` (page, agent, server) і `pos_event_level` (info, warning, error) з перекладами.
3. `write(events)` — до 200 подій; сервер ставить `user`, `ip`, `server_time`; касир — лише для своєї каси; ключ програми каси — лише для каси програми; більше 200 — «Забагато подій в одному пакеті»; невідомий рівень/джерело — подія відкидається з відповіддю в результаті (`rejected`).
4. Маскування `data` і `message` за розділом «Маскування» (ключі будь-якої вкладеності, без урахування регістру; картка — останні 4 цифри); `data` обрізається до 64 КБ з позначкою `truncated`.
5. `log_event(event, level, message, data, **context)` — запис із джерелом «Сервер»; помилка запису журналу не викидається (пишеться в журнал помилок платформи).

## Тести
- [x] `test_structure_fields_and_types` — поля, типи, довжини за описом; `data` — JSON; індекси.
- [x] `test_enums_translated` — значення перерахувань і українські назви.
- [x] `test_write_sets_server_fields` — клієнтські `user`, `ip`, `server_time` ігноруються.
- [x] `test_write_batch_limit` — 201 подія → «Забагато подій в одному пакеті».
- [x] `test_write_rejects_bad_level` — невідомий рівень → у `rejected`, решта записана.
- [x] `test_cashier_only_own_register` — касир чужої каси → відмова.
- [x] `test_masking_nested_secrets` — `password`, `PIN`, `Authorization`, `token` у вкладених об'єктах → «••••».
- [x] `test_masking_card_number` — номер картки → `**** 1234`.
- [x] `test_truncate_large_data` — `data` 100 КБ → ≤ 64 КБ і `truncated`.
- [x] `test_records_immutable` — зміна/видалення запису → помилка.
- [x] `test_log_event_server_source` — `log_event` пише джерело «Сервер»; помилка всередині не виходить назовні.
- [x] `test_roles` — читання «Адміністратор», «Керівник»; «Касир» не читає чужі події.

## Поза межами
Звіт і очищення — ROZ-301. Події конкретних дій — задачі РМК.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
