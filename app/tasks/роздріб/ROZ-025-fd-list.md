---
id: ROZ-025
title: Фіскальний пристрій — форма списку і вибору, відбори, пошук
kind: list
docs: роздріб/фіскальні-пристрої.md
sections: Структура (подання, пошук); Форми
depends: ROZ-002, ROZ-024
files: beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting_list.js, beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_025_fd_list.py
---

# Фіскальний пристрій — форма списку і вибору, відбори, пошук

## Мета
Список і вибір пристроїв показують потрібні колонки, відбори й шукають за назвою та фіскальним номером.

## Що зробити
1. Колонки списку: Найменування, Провайдер, Фіскальний номер, Організація, Стан зв'язку; відбори — організація, провайдер; позначені на видалення приховані за замовчуванням.
2. Форма вибору: Найменування, Провайдер; подання посилання «{title} ({назва провайдера})»; пошук за `title` і `fiscal_number`.
3. Групи форми елемента «Основне», «Облікові дані», «Офлайн і зміна» (розкладка в `.json`).

## Тести
- [x] `test_list_columns_and_filters` — `get_list_settings` повертає 5 колонок у вказаному порядку; відбори `organization`, `provider`.
- [x] `test_marked_hidden_by_default` — позначений на видалення не в `frappe.get_list` за замовчуванням.
- [x] `test_link_title_includes_provider` — `get_link_title("Fiscal Device Setting", name) == "Каса-1 (Checkbox)"`.
- [x] `test_search_by_title` — пошук «Каса» знаходить пристрій.
- [x] `test_search_by_fiscal_number` — пошук «4000123456» знаходить той самий.
- [x] `test_form_groups` — розкладка містить секції «Основне», «Облікові дані», «Офлайн і зміна» у цьому порядку.

## Поза межами
Права на секрети — ROZ-002.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
