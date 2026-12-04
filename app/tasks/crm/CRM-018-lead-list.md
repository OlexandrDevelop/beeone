---
id: CRM-018
title: Ліди — список, відбори та команди
kind: list
docs: crm/ліди.md
sections: Форми; Права
depends: CRM-006, CRM-015, CRM-017
files: beeone_app/crm/doctype/lead/lead_list.js, beeone_app/crm/platform.py
tests: beeone_app/tests/crm/test_crm_018_lead_list.py
---

# Ліди — список, відбори та команди

## Мета
Реалізувати один визначений сценарій за «Форми; Права» у `docs/crm/ліди.md` без змін нормативних ідентифікаторів, інших модулів та невизначених технічних рішень.

## Що зробити
1. Колонки: `lead_name`, `main_phone`, `main_email`, `source`, `stage`, `status`, `responsible`, `expected_amount`, `last_activity`; групування за stage.
2. Відбори stage/status/source/employee/Мої/Без активності з налаштовуваним порогом 14 днів.
3. Команди елемента: нова подія, нове завдання, кваліфікувати, конвертувати, lost; виконують server actions CRM-015/CRM-016/CRM-017.
4. Server-side RLS однаковий для списку, export, select і REST. Позначені на видалення приховані з вибору.

## Тести
- [x] `test_lead_list_columns_filters` — Всі нормативні колонки й фільтри.
- [x] `test_idle_threshold_config` — Поріг N днів береться з налаштування, не жорстка константа.
- [x] `test_my_leads_rls_enforced_server` — Чужі ліди не повертаються у списку і REST.
- [x] `test_commands_use_server_policy` — Конвертація і Restore не можуть обходити серверні перевірки.
- [x] `test_deleted_not_selectable` — Позначений Lead недоступний у формі вибору.

## Критерії готовності
- Усі тести зазначеного файлу `tests` фактично зелені; позначка `[x]` без результату запуску не є доказом.
- Кожне правило має позитивний і негативний тест; не змінювати назви полів, податкові схеми та права без погодженої зміни `docs/`.
- Перевірка в повному наборі `dev/test-all.sh` виконується рецензентом; незалежний review і зафіксований commit є обов'язковими.

## Поза межами
Побудова звіту воронки CRM-012 — інша задача.
