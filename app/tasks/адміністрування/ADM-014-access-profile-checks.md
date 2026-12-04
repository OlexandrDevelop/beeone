---
id: ADM-014
title: Профілі доступу — перевірки і захист системного профілю
kind: checks
docs: адміністрування/профілі-доступу.md
sections: Перевірки при записі; Права
depends: ADM-002, ADM-012, FND-005
files: beeone_app/administration/doctype/access_profile/access_profile.py
tests: beeone_app/tests/administration/test_adm_014_profile_checks.py
---

# Профілі доступу — перевірки і захист системного профілю

## Мета
Реалізувати один визначений сценарій за «Перевірки при записі; Права» у `docs/адміністрування/профілі-доступу.md` без змін нормативних ідентифікаторів, інших модулів та невизначених технічних рішень.

## Що зробити
1. Server `validate` робить case-insensitive unique `profile_name`, не дозволяє порожній `roles`, дублі ролей і видів доступу, недозволену Role.
2. Дослівні помилки з таблиці docs для пустої назви, дублю, пустої ролі, змін administrator, deletion mark; protected checks і прямий API.
3. Профіль, на який посилається Access Group, не видаляється фізично; взаємопов'язані об'єкти — через платформу видалення позначених.
4. RLS немає; edit/mark тільки System Manager, груповому відповідальному — лише read.

## Тести
- [x] `test_name_required_and_unique` — Порожнє ім'я → «Не заповнено поле „Найменування“»; case-insensitive duplicate rejected.
- [x] `test_roles_nonempty_and_unique` — Порожній `roles` → «У профілі не вказано жодної ролі»; дубль ролі із номером рядка.
- [x] `test_access_kind_unique` — Дубль `access_kind` з row number rejected.
- [x] `test_admin_role_set_locked` — Зміна administrator → «Склад профілю „Адміністратор“ змінювати не можна».
- [x] `test_admin_delete_mark_locked` — Admin mark → «Профіль „Адміністратор“ не можна позначити на видалення».
- [x] `test_read_only_for_other_roles` — Без System Manager зміна через direct API заборонена.
- [x] `test_deletion_reference_guard` — Позначка на видалення не виконує фізичне delete profile із групами.

## Критерії готовності
- Усі тести зазначеного файлу `tests` фактично зелені; позначка `[x]` без результату запуску не є доказом.
- Кожне правило має позитивний і негативний тест; не змінювати назви полів, податкові схеми та права без погодженої зміни `docs/`.
- Перевірка в повному наборі `dev/test-all.sh` виконується рецензентом; незалежний review і зафіксований commit є обов'язковими.

## Поза межами
Синхронізація платформових ролей ADM-013.
