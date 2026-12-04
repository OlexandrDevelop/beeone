---
id: BUH-110
title: Закриття періоду — поведінка полів шапки
kind: behavior
docs: бухоблік/закриття-періоду.md
sections: Поведінка полів › Шапка
depends: BUH-009, BUH-005, FND-004, FND-005
needs: компанія/організації.md, компанія/нумерація.md, зарплата/співробітники.md, фінанси/закриття-місяця.md
files: beeone_app/ledger/doctype/ledger_period_closing/ledger_period_closing_form.py, beeone_app/ledger/doctype/ledger_period_closing/ledger_period_closing.js, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_110_period_closing_header_behavior.py
---

# Закриття періоду — поведінка полів шапки

## Мета
Організація і місяць закриття підставляються й перераховують ТЧ «Кроки»; дата і стан розраховуються.

## Що зробити
1. `on_create`: `organization` — основна організація користувача (або з відбору списку); `period` — попередній місяць відносно поточної дати, якщо він уже закритий (є проведене закриття) — перший незакритий місяць організації; `responsible` — співробітник користувача; `owner`.
2. `on_change("organization")`: ТЧ «Кроки» перезаповнюється (усі «Не виконано»; К5 «Не потрібен» за періодичністю); номер перепризначається при записі.
3. `on_change("period")`: значення приводиться до першого числа місяця; `posting_date` = останній день місяця, `posting_time` = 23:59:59; ТЧ «Кроки» перезаповнюється: К0–К4 «Не виконано», К5 — «Не потрібен», якщо місяць не кінець періоду `result_closing_period`.
4. `@choice("Ledger Period Closing", "organization")`: організації, що ведуть бухоблік у вибраному місяці, доступні користувачу; `period` — не раніше місяця початку бухобліку організації; `responsible` — не звільнені співробітники організації.
5. Видимість: `organization` — якщо їх більше однієї; `organization`, `period` — лише для читання після проведення; `closing_state` у списку й шапці має колір: зелений — Виконано, жовтий — з попередженнями, червоний — Помилка (`state_color()`).
6. Правило К5: `step5_needed(policy, period)`: `month` — завжди; `quarter` — березень, червень, вересень, грудень; `year` — грудень.

## Тести
- [x] `test_default_period_previous_month` — `on_date("2026-04-10")`: `period = 2026-03-01`, `posting_date = 2026-03-31`, час 23:59:59.
- [x] `test_default_period_first_unclosed` — при `on_date("2026-05-10")` і проведених закриттях січня–березня попередній місяць (квітень) незакритий → `period = 2026-04-01`; якщо закрито й квітень — `period = 2026-05-01`.
- [x] `test_period_snapped_and_posting_date` — `change(doc, "period", "2026-02-17")` → `period = 2026-02-01`, `posting_date = 2026-02-28`.
- [x] `test_steps_filled_six` — після зміни місяця ТЧ має 6 рядків К0…К5 в порядку з усіма «Не виконано» (місячна періодичність).
- [x] `test_step5_skipped_quarter` — `quarter`: для лютого К5 = «Не потрібен», для березня «Не виконано».
- [x] `test_step5_year` — `year`: лише грудень — «Не виконано», решта «Не потрібен».
- [x] `test_org_change_refills_steps` — зміна організації скидає стани кроків у «Не виконано».
- [x] `test_org_choice_with_ledger_only` — організація без бухобліку у вибраному місяці не пропонується.
- [x] `test_period_not_before_start` — місяць до початку бухобліку (запис Ledger Policy від 2026-02-01) не пропонується.
- [x] `test_state_color` — `state_color(done)` = green, `warning` = orange (жовтий), `error` = red.
- [x] `test_readonly_after_submit` — після проведення `organization` і `period` лише для читання.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Перевірки при запису — BUH-118.
