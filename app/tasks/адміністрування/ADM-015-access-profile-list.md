---
id: ADM-015
title: Профілі доступу — список і вибір
kind: list
docs: адміністрування/профілі-доступу.md
sections: Форми; Права
depends: ADM-002, ADM-014
files: beeone_app/administration/doctype/access_profile/access_profile_list.js
tests: beeone_app/tests/administration/test_adm_015_profile_list.py
---

# Профілі доступу — список і вибір

## Мета
Реалізувати один визначений сценарій за «Форми; Права» у `docs/адміністрування/профілі-доступу.md` без змін нормативних ідентифікаторів, інших модулів та невизначених технічних рішень.

## Що зробити
1. Колонки списку: назва, опис, supplied indicator і розрахункова кількість груп; сортування за `profile_name`.
2. За замовчуванням marked for deletion приховані; окремий фільтр показу marked; форма вибору їх не повертає.
3. Форма елемента має вкладки `roles`, `access_kinds`, `is_supplied`, `supplied_id`, `role_profile` та команди, permission gating server-side.

## Тести
- [x] `test_list_expected_fields` — Чотири колонки й сортування по назві.
- [x] `test_deleted_filter_default` — Позначені приховані за замовчуванням.
- [x] `test_selector_excludes_deleted` — Форма вибору не повертає marked.
- [x] `test_group_count_not_stored` — Кількість груп рахується по linked Access Group.
- [x] `test_read_only_metadata_tab` — supplied fields доступні лише як read-only.

## Критерії готовності
- Усі тести зазначеного файлу `tests` фактично зелені; позначка `[x]` без результату запуску не є доказом.
- Кожне правило має позитивний і негативний тест; не змінювати назви полів, податкові схеми та права без погодженої зміни `docs/`.
- Перевірка в повному наборі `dev/test-all.sh` виконується рецензентом; незалежний review і зафіксований commit є обов'язковими.

## Поза межами
Ніяких змін ролей без ADM-014.
