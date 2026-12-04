---
id: BUH-138
title: ОСВ — поведінка параметрів (зміна періоду)
kind: behavior
docs: бухоблік/звіт-осв.md
sections: Параметри і відбори › Поведінка параметрів
depends: BUH-012
files: beeone_app/ledger/report/ledger_trial_balance/ledger_trial_balance.js, beeone_app/ledger/report/ledger_trial_balance/ledger_trial_balance_form.py
tests: beeone_app/tests/ledger/test_buh_138_osv_params_behavior.py
---

# ОСВ — поведінка параметрів (зміна періоду)

## Мета
Зміна початку періоду пізніше за кінець зсуває кінець на останній день місяця початку.

## Що зробити
1. `on_filter_change(filters, name)`: якщо `date_from > date_to` після зміни `date_from` — `date_to` = останній день місяця `date_from`; `detail_level = Рахунки` не змінює інші параметри.
2. Кнопки швидкого вибору виставляють обидві дати.

## Тести
- [x] `test_date_from_after_date_to` — `date_from = 2026-05-10`, `date_to = 2026-04-30` → `date_to = 2026-05-31`.
- [x] `test_date_from_before_keeps_date_to` — `date_from = 2026-04-10`, `date_to = 2026-04-30` → без змін.
- [x] `test_leap_february` — `date_from = 2028-02-10` → `date_to = 2028-02-29`.
- [x] `test_preset_sets_both` — пресет «квартал» виставляє обидві дати.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
