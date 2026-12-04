---
id: ROZ-044
title: Каса РРО — форма списку і вибору, стан зміни, відбори, команди
kind: list
docs: роздріб/каси-рро.md
sections: Форми; Права
depends: ROZ-003, ROZ-004
files: beeone_app/retail/doctype/pos_register/pos_register_list.js, beeone_app/retail/doctype/pos_register/pos_register.js, beeone_app/retail/doctype/pos_register/pos_register.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_044_pos_register_list.py
---

# Каса РРО — форма списку і вибору, стан зміни, відбори, команди

## Мета
Список кас показує магазин, склад, пристрій і стан зміни; з форми каси відкриваються РМК і зміна.

## Що зробити
1. Список: Найменування, Магазин, Склад, Фіскальний пристрій, Стан зміни (обчислюване: `open` / `closing` / `close_error`, інакше «Закрита»); відбори — організація, магазин; приховувати позначені на видалення.
2. Функція `shift_state_of(pos_register) -> str` (стан останньої зміни каси або `closed`, якщо змін немає).
3. Форма вибору: Найменування, Магазин.
4. Форма елемента: вкладки «Основне», «Розрахунки» (еквайринг, роздрібний покупець), «Касири»; команди «Відкрити РМК» (відкриває сторінку `pos-workplace` з цією касою), «Відкрити зміну» (викликає ROZ-053).
5. Права: читання — «Касир» (лише свої каси за ТЧ «Касири»), «Бухгалтер», «Керівник»; зміна — «Адміністратор», «Керівник».

## Тести
- [x] `test_shift_state_without_shifts` — `closed`.
- [x] `test_shift_state_open` — відкрита зміна → `open`.
- [x] `test_shift_state_uses_latest_shift` — стара закрита й нова відкрита → `open`.
- [x] `test_shift_state_close_error` — остання `close_error` → `close_error`.
- [x] `test_list_columns_and_filters` — п'ять колонок; відбори `organization`, `store`.
- [x] `test_marked_hidden`.
- [x] `test_cashier_sees_only_own_registers` — касир каси А не бачить каси Б у `frappe.get_list`.
- [x] `test_accountant_sees_all_read_only`.
- [x] `test_link_title_and_search` — пошук за `title`; подання посилання — `title`.

## Поза межами
Сторінка РМК — ROZ-300…

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
