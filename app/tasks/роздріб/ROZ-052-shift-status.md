---
id: ROZ-052
title: Зміна РРО — стани і команди: Відкрита → Закривається → Закрита / Помилка закриття
kind: status
docs: роздріб/зміна.md
sections: Поведінка полів › Стан зміни; Статуси
depends: ROZ-004, ROZ-051, FND-007
files: beeone_app/retail/platform.py, beeone_app/retail/shift_states.py, beeone_app/retail/doctype/pos_shift/pos_shift.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_052_pos_shift_status.py
---

# Зміна РРО — стани і команди: Відкрита → Закривається → Закрита / Помилка закриття

## Мета
Стан зміни змінюється лише дозволеними переходами й командами, з правами за касиром.

## Що зробити
1. Машина станів `STATUS_MACHINES["POS Shift"]` у `platform.py` (формат `beeone_status_machines`): `open → closing`; `closing → closed`; `closing → close_error`; `close_error → closing`; зі `closed` переходів немає. Команди: «Відкрити зміну» (створення), «X-звіт» (без переходу), «Закрити зміну» (`open → closing`), «Повторити закриття» (`close_error`/`closing → closing`).
2. `beeone_app/retail/shift_states.py`: `set_state(shift, new_state)` — перевіряє перехід; недозволений — «Недозволений перехід стану зміни: {з} → {в}»; вручну поле `shift_state` змінювати не можна — «Стан зміни змінюється лише командами».
3. Права: «Закрити зміну» та «Повторити закриття» — касир із `can_close_shift` на цій касі або «Керівник»; інакше «У користувача немає права закривати зміну».
4. Побічні дії «Закрита»: створення звіту про роздрібні продажі (ROZ-155), заборона проведення чеків (ROZ-078).

## Тести
- [x] `test_allowed_transitions` — для кожного дозволеного переходу `set_state` проходить.
- [x] `test_closed_is_final` — `closed → open` → «Недозволений перехід стану зміни: closed → open».
- [x] `test_open_cannot_jump_to_closed` — `open → closed` → «Недозволений перехід стану зміни: open → closed».
- [x] `test_close_error_retry` — `close_error → closing` дозволено.
- [x] `test_direct_field_edit_rejected` — `doc.shift_state = "closed"; doc.save()` → «Стан зміни змінюється лише командами».
- [x] `test_close_command_requires_can_close_shift` — касир з `can_close_shift = 0` → «У користувача немає права закривати зміну»; «Керівник» дозволено.
- [x] `test_machine_registered` — `STATUS_MACHINES["POS Shift"]` містить ці переходи.
- [x] `test_commands_exposed` — список команд для стану `open`: «X-звіт», «Закрити зміну»; для `close_error`: «Повторити закриття».

## Поза межами
Реалізація викликів провайдера — ROZ-053…ROZ-055.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
