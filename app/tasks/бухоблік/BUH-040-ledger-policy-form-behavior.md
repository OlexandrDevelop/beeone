---
id: BUH-040
title: Параметри бухобліку — заповнення й поведінка полів форми запису
kind: behavior
docs: бухоблік/параметри-бухобліку.md
sections: Форма запису › Організація, Діє з, Вести бухоблік, Форма фінансової звітності, Періодичність закриття, Коментар
depends: BUH-005, FND-004, FND-005
needs: компанія/організації.md, адміністрування/групове-перепроведення.md
files: beeone_app/ledger/doctype/ledger_policy/ledger_policy_form.py, beeone_app/ledger/doctype/ledger_policy/ledger_policy.js, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_040_ledger_policy_form_behavior.py
---

# Параметри бухобліку — заповнення й поведінка полів форми запису

## Мета
Нова форма параметрів бухобліку сама підставляє організацію, місяць, «Вести бухоблік» за видом особи та значення за замовчуванням.

## Що зробити
1. `on_create`: `organization` — з відбору списку/картки організації, інакше основна організація користувача (`компанія/налаштування-користувачів.md`); `period` = перше число поточного місяця; `ledger_enabled` = 1 для `legal_entity`, 0 для `individual_entrepreneur`; `statement_form = small`; `result_closing_period = month`.
2. `on_copy`: `period` = перше число місяця, наступного за `period` оригіналу; решта — з оригіналу (`ledger_enabled` перевіряється за видом особи).
3. `on_change("organization")`: `ledger_enabled` за видом особи нової організації; `period` = перше число поточного місяця, якщо для нової організації вже є запис з поточним `period`.
4. `on_change("period")`: значення приводиться до першого числа місяця.
5. `@choice("Ledger Policy", "organization")`: без позначених на видалення, лише доступні користувачу (RLS).
6. Видимість: `organization` видима, якщо в базі більше однієї організації; `ledger_enabled` видима завжди, лише для читання; `statement_form` і `result_closing_period` доступні, лише якщо `ledger_enabled`.
7. Після запису з `ledger_enabled` = 1 форма отримує підказку «Документи організації, проведені з {місяць}, сформують проводки після перепроведення. Перепровести зараз?»; «так» відкриває групове перепроведення (`адміністрування/групове-перепроведення.md`) з відбором за організацією і періодом (серверна функція `repost_hint(doc)` повертає текст і параметри відбору).

## Тести
- [x] `test_defaults_legal_entity` — юрособа: `ledger_enabled = 1`, `statement_form = small`, `result_closing_period = month`, `period` = 2026-03-01 при `on_date("2026-03-15")`.
- [x] `test_defaults_fop_disabled` — ФОП: `ledger_enabled = 0`.
- [x] `test_org_from_user_default` — без відбору `organization` = основна організація користувача.
- [x] `test_org_change_updates_enabled` — зміна організації з юрособи на ФОП → `ledger_enabled = 0`.
- [x] `test_org_change_keeps_current_month_period` — у новій організації вже є запис на поточний місяць (2026-03-01): `period` = 2026-03-01; унікальність спрацьовує при записі (див. BUH-041). Рішення: опис вимагає лише підстановки першого числа поточного місяця.
- [x] `test_copy_next_month` — копія запису з `period = 2026-03-01` має `period = 2026-04-01`.
- [x] `test_period_snapped_to_month_start` — `change(doc, "period", "2026-03-17")` → `2026-03-01`.
- [x] `test_choice_excludes_deleted_org` — організація з `deletion_mark = 1` не вибирається.
- [x] `test_dependent_fields_hidden_when_disabled` — метадані форми для `ledger_enabled = 0` ховають/блокують `statement_form` і `result_closing_period`.
- [x] `test_repost_hint_text` — `repost_hint(doc)` для травня 2026 → текст «Документи організації, проведені з травня 2026, сформують проводки після перепроведення. Перепровести зараз?» і відбір {organization, from: 2026-05-01}.
- [x] `test_single_org_hides_organization` — в базі одна організація — поле приховане, значення заповнене.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Серверні перевірки — BUH-041. Рішення: оскільки `ledger_enabled` визначається видом особи і заблоковане, підказка про перепроведення показується при першому записі параметрів юрособи або при зміні `period` — найближче до BAS, де початок ведення обліку задає дату початку проводок.
