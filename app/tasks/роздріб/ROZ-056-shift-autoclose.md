---
id: ROZ-056
title: Зміна РРО — регламентне автозакриття за часом і попередження про тривалість
kind: processing
docs: роздріб/зміна.md, роздріб/фіскальні-пристрої.md
sections: Зміна › Призначення (фіскальні вимоги), Перевірки (24 години); Фіскальні пристрої › Автозакриття зміни о
depends: ROZ-055, ROZ-002
needs: звітність/регістр-параметри-податків.md
files: beeone_app/retail/shift_service.py, beeone_app/retail/tasks.py
tests: beeone_app/tests/retail/test_roz_056_pos_shift_autoclose.py
---

# Зміна РРО — регламентне автозакриття за часом і попередження про тривалість

## Мета
Зміни автоматично закриваються в `auto_close_time` пристрою; касир бачить попередження, коли зміна триває понад допустимі години.

## Що зробити
1. `beeone_app/retail/tasks.py`: `auto_close_shifts()` (щохвилини через `scheduler_events`-реєстрацію модуля) — для кожної відкритої зміни, пристрій каси якої має `auto_close_time` ≤ поточний час доби і зміна відкрита до цього часу цієї доби, викликає `close_shift(shift, counted_cash=expected_cash)` від імені системи; помилки не зупиняють решту; успіх/помилка пишуться в `Activity Log`.
2. Зміна з чеками `offline_pending` не закривається автоматично (лишається, запис «Автозакриття відкладено: є офлайн-чеки»).
3. `shift_age_hours(shift) -> float`; `shift_too_long(shift) -> bool` (> `shift_max_hours`, 24).
4. `check_shift_age(shift)` для відкриття чека: якщо зміна довша за `shift_max_hours` — `frappe.throw("Зміна триває понад 24 години: закрийте і відкрийте нову")` (текст дослівний з опису; поріг спрацювання — значення `shift_max_hours`).

## Тести
- [x] `test_autoclose_at_time` — `auto_close_time = 23:30`, зараз 23:31, зміна відкрита → закрита, `counted_cash == expected_cash`.
- [x] `test_not_before_time` — зараз 23:29 → зміна відкрита.
- [x] `test_no_autoclose_without_time` — `auto_close_time` порожнє → зміна відкрита.
- [x] `test_autoclose_postponed_with_offline_receipts` — є `offline_pending` чек → зміна відкрита, запис журналу «Автозакриття відкладено: є офлайн-чеки».
- [x] `test_one_failure_does_not_stop_others` — перша зміна помиляється (режим `error`), друга закривається.
- [x] `test_shift_age_hours` — відкрита 26.5 год тому → `26.5`; `shift_too_long` істина.
- [x] `test_check_shift_age_throws` — «Зміна триває понад 24 години: закрийте і відкрийте нову».
- [x] `test_check_shift_age_uses_parameter` — `shift_max_hours = 12`, зміна 13 год → `shift_too_long` істина і `check_shift_age` кидає помилку; зміна 11 год — ні.

## Поза межами
Перевірка при відкритті чека — ROZ-079 (викликає `check_shift_age`).

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
