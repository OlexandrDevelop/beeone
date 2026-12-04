---
id: ZVT-028
title: XML ДПС — версійні XSD і перевірка пакетів
kind: integration
docs: звітність/xml-формати.md
sections: Структура файла; Довідники кодів ДПС; Імена файлів; Кроки алгоритму; Перевірки
depends: ZVT-022, ZVT-002, ZVT-003
files: beeone_app/tax_reporting/integrations/tax_xml.py, beeone_app/tax_reporting/platform.py
tests: beeone_app/tests/tax_reporting/test_zvt_028_dps_xml.py
---

# XML ДПС — версійні XSD і перевірка пакетів

## Мета
Реалізувати визначений integration за `docs/звітність/xml-формати.md`, не підмінюючи версійні податкові правила або офіційні схеми припущеннями.

## Що зробити
1. Для кожного tax document type підбирати XSD лише за підтвердженим versioned registry (C_DOC, C_DOC_SUB, C_DOC_VER, valid_from); unsupported/date-mismatched profile не вгадувати й блокувати export.
2. Складати DECLAR з DECLARHEAD/DECLARBODY із нормалізованими строками/числами, коректним windows-1251 encoding та нормативним ім'ям файла; для пакета додатків формувати LINKED_DOCS.
3. До запису файлу виконати справжню валідацію XSD; schema absent/invalid body/невідповідний C_DOC чи заголовок забороняє формування придатного до підпису XML.
4. Оновлення XSD/кодів пільг/причин — контрольований адміністративний реліз із version + evidence, ніяких прихованих hard-coded полів як replacement офіційній схемі. Актуальний XSD вимагає перевірки ДПС перед production.

## Тести
- [x] `test_dps_schema_missing_blocks` — Відсутня XSD за потрібною датою → «Схему ДПС {xsd} відсутня»; не повертається придатний файл.
- [x] `test_declara_head_versioned` — DECLARHEAD містить версію, TIN, period і C_DOC/C_DOC_SUB/C_DOC_VER з нормативного registry.
- [x] `test_xsd_invalid_body_fails` — Невідомий/помилковий елемент body → «XML не відповідає схемі ДПС …»; файл не створено.
- [x] `test_attachment_package_linked_docs` — Основний + Д1/Д5 створюють один зв'язаний пакет із коректними LINKED_DOCS.
- [x] `test_windows1251_and_decimal` — Дати й грошові значення відповідають профілю XSD/кодуванню і round-to-2.
- [x] `test_schema_upgrade_requires_explicit_registry` — Нова невідома версія не приймається без administrator review/update.

## Критерії готовності
- Відповідні позитивні, негативні, concurrent/rollback assertions виконані у вказаному test file з доказом commit/exit code/expected/actual.
- Незалежний рецензент звірив source docs, реєстри, immutability та права, зберіг execution evidence. Чекбокси самі по собі не доказ.
- Регуляторні версії/XSD/API/строки не вважаються перевіреними без окремого актуального зовнішнього підтвердження.

## Поза межами
КЕП/сертифікати/транспорт ДПС/квитанції — ZVT-029; бізнес-формули декларацій — задачі звітів.
