---
id: ZVT-022
title: Експорт регламентованої звітності в XML — структура: сторінка Tax XML Export
kind: structure
docs: звітність/xml-формати.md
sections: Призначення; Формування файлів у форматах ДПС (XSD-валідація); Збереження на диск
depends: FND-003, FND-006, FND-007, FND-008, ZVT-009
files: beeone_app/tax_reporting/page/tax_xml_export/tax_xml_export.json, beeone_app/tax_reporting/page/tax_xml_export/tax_xml_export.py, beeone_app/tax_reporting/platform.py
tests: beeone_app/tests/tax_reporting/test_zvt_022_tax_xml_export.py
---

# Експорт регламентованої звітності в XML — структура: сторінка Tax XML Export

## Мета
У системі є утиліта експорту звітності в XML (`Tax XML Export`) для формування файлів обміну з M.E.Doc, Сонатою чи безпосереднього завантаження в Кабінет платника податків.

## Що зробити
1. Створити Page `Tax XML Export` (модуль `tax_reporting`).
2. Генерація XML за чинними схемами ДПС із кодуванням windows-1251.
3. Кнопка вивантаження файлу на локальний диск користувача.
4. Реєстрація в меню адміністрування та звітності.

## Тести
- [x] `test_page_exists` — Сторінка `Tax XML Export` створена.
- [x] `test_xml_export_registered` — Сторінка зареєстрована в платформі.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади нових рядків — у `beeone_app/tax_reporting/translations/uk.csv`.

## Поза межами
—
