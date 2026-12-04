---
id: CRM-017
title: Ліди — стани, етапи та регістр воронки
kind: status
docs: crm/ліди.md
sections: Поведінка полів: stage,status,last_activity; Алгоритм А3
depends: CRM-006, CRM-004, CRM-014, CRM-016
files: beeone_app/crm/doctype/lead/lead.py, beeone_app/crm/platform.py
tests: beeone_app/tests/crm/test_crm_017_lead_status.py
---

# Ліди — стани, етапи та регістр воронки

## Мета
Реалізувати один визначений сценарій за «Поведінка полів: stage,status,last_activity; Алгоритм А3» у `docs/crm/ліди.md` без змін нормативних ідентифікаторів, інших модулів та невизначених технічних рішень.

## Що зробити
1. Переходи Новий → В роботі від виконаної події/завдання, Кваліфікований за командою/порядком етапів; Won конвертує лише через CRM-016.
2. Lost вимагає причину, виключає з розсилок за налаштуванням; converted/lost забороняє пряме повернення на open, окрім ролі керівника і команди Restore.
3. На зміну етапу й відповідального — запис у регістр воронки з попереднім/новим етапом, часом, Employee; `last_activity` оновити.
4. Неприпустимий перехід відхиляти в API/server hooks, не тільки в UI.

## Тести
- [x] `test_new_event_sets_in_progress` — Перша виконана подія змінює статус на В роботі та last_activity.
- [x] `test_stage_history_prev_and_next` — Зміна етапу пише one register row із before/after.
- [x] `test_won_calls_conversion_atomically` — Won призводить до CRM-016, а не просто встановлення converted.
- [x] `test_lost_requires_reason` — Lost без reason відхиляється.
- [x] `test_restore_permissions` — Менеджер не відновлює, керівник може; direct writes заблоковані.
- [x] `test_no_duplicate_history_on_retry` — Ідемпотентний повтор не додає дубль переходу.

## Критерії готовності
- Усі тести зазначеного файлу `tests` фактично зелені; позначка `[x]` без результату запуску не є доказом.
- Кожне правило має позитивний і негативний тест; не змінювати назви полів, податкові схеми та права без погодженої зміни `docs/`.
- Перевірка в повному наборі `dev/test-all.sh` виконується рецензентом; незалежний review і зафіксований commit є обов'язковими.

## Поза межами
Форма списку CRM-018.
