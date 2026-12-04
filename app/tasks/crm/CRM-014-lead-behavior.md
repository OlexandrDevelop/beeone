---
id: CRM-014
title: Ліди — поведінка полів і контактна інформація
kind: behavior
docs: crm/ліди.md
sections: Поведінка полів: code, lead_name, is_company, main_phone, main_email, responsible; контактний регістр
depends: CRM-006, FND-004, CRM-003
files: beeone_app/crm/doctype/lead/lead_form.py, beeone_app/crm/doctype/lead/lead.py
tests: beeone_app/tests/crm/test_crm_014_lead_fields.py
---

# Ліди — поведінка полів і контактна інформація

## Мета
Реалізувати один визначений сценарій за «Поведінка полів: code, lead_name, is_company, main_phone, main_email, responsible; контактний регістр» у `docs/crm/ліди.md` без змін нормативних ідентифікаторів, інших модулів та невизначених технічних рішень.

## Що зробити
1. При створенні `status=Новий`, `stage=Новий`, `created_on=now`, `responsible` = співробітник поточного користувача; код новий і унікальний при копіюванні.
2. При `is_company=false` очищати/ховати `contact_name`; при true вимагати ім'я в CRM-015, але не підміняти його старим `contact_person`.
3. Поля `main_phone`, `main_email` читати/записувати через `контрагенти/контактна-інформація.md` (власник Лід), нормалізувати `phone_digits`, не створювати другого primary storage.
4. При зміні суми/дати/відповідального тригерити оновлення прогнозу/активності лише після збереження, без непогоджених побічних ефектів.

## Тести
- [x] `test_default_new_and_copy` — New/Copy: різні `code`; `stage/status=Новий`; conversion link очищено.
- [x] `test_company_contact_visibility` — Зміна компанії ховає контактну особу та очищує відповідне поле при false.
- [x] `test_contact_registry_roundtrip` — Введення телефону/email створює чи змінює рядок регістра, картка показує обчислені primary values.
- [x] `test_no_duplicate_contact_storage` — Контакт не дублюється у самостійному Lead-джерелі.
- [x] `test_responsible_employee_default` — Відповідальний — активний Employee поточного користувача.

## Критерії готовності
- Усі тести зазначеного файлу `tests` фактично зелені; позначка `[x]` без результату запуску не є доказом.
- Кожне правило має позитивний і негативний тест; не змінювати назви полів, податкові схеми та права без погодженої зміни `docs/`.
- Перевірка в повному наборі `dev/test-all.sh` виконується рецензентом; незалежний review і зафіксований commit є обов'язковими.

## Поза межами
Пошук дублів і валідація CRM-015, конвертація CRM-016, етапи CRM-017.
