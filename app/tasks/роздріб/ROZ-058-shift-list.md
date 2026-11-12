---
id: ROZ-058
title: Зміна РРО — форма списку, відбори, швидкий відбір «Відкриті», права
kind: list
docs: роздріб/зміна.md
sections: Форми; Права
depends: ROZ-004, ROZ-055
files: hivefirm/retail/doctype/pos_shift/pos_shift_list.js, hivefirm/retail/doctype/pos_shift/pos_shift.js, hivefirm/retail/translations/uk.csv
tests: hivefirm/tests/retail/test_roz_058_pos_shift_list.py
---

# Зміна РРО — форма списку, відбори, швидкий відбір «Відкриті», права

## Мета
Список змін зручний для касира й керівника; з форми доступні команди зміни.

## Що зробити
1. Колонки: Дата, Каса РРО, Касир, Стан, Продано (готівкою + карткою), Розбіжність; відбори — каса, стан, період; швидкий відбір «Відкриті» (`shift_state in (open, closing, close_error)`).
2. Форма: шапка, блок «Звіти» (X/Z-звіти), команди «X-звіт», «Закрити зміну», «Повторити закриття», «Створити службове внесення» (ROZ-059).
3. Права: відкриття/закриття — «Касир» (закриття за `can_close_shift`), «Керівник»; читання — «Бухгалтер»; RLS за організацією; «Касир» бачить зміни своїх кас.

## Тести
- [ ] `test_list_columns` — шість колонок у вказаному порядку.
- [ ] `test_quick_filter_open` — відфільтровує `open`, `closing`, `close_error`, не `closed`.
- [ ] `test_total_sold_column` — `sell_cash 25 + sell_card 15 → 40.00`.
- [ ] `test_cashier_sees_own_registers_shifts` — зміни чужої каси не видно.
- [ ] `test_accountant_reads_all_in_org`.
- [ ] `test_rls_by_organization` — користувач з правом лише на організацію А не бачить змін організації Б.
- [ ] `test_form_commands_by_state` — для `open` є «X-звіт», «Закрити зміну»; для `closed` їх немає.

## Поза межами
Права на дії — ROZ-052.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
