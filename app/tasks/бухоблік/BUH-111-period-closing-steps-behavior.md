---
id: BUH-111
title: Закриття періоду — ТЧ «Кроки»: склад, стани, лічильники, повідомлення
kind: behavior
docs: бухоблік/закриття-періоду.md
sections: Поведінка полів › ТЧ «Кроки»; Підсумки документа
depends: BUH-110
files: beeone_app/ledger/doctype/ledger_period_closing/ledger_period_closing_form.py, beeone_app/ledger/closing/__init__.py
tests: beeone_app/tests/ledger/test_buh_111_period_closing_steps_behavior.py
---

# Закриття періоду — ТЧ «Кроки»: склад, стани, лічильники, повідомлення

## Мета
ТЧ «Кроки» має фіксований склад і оновлюється після виконання або скасування кроку.

## Що зробити
1. Рядки не додаються й не видаляються користувачем; порядок К0–К5; сервер перевіряє повний впорядкований склад (`validate`).
2. Функції `closing.record_step_result(doc, step, state, count, amount, messages)` і `closing.reset_steps(doc, from_step=None)`: записують `state`, `entries_count`, `entries_amount`, `message` (по рядку на повідомлення), `executed_at`; після кожної дії перераховують `closing_state`.
3. Після скасування: `entries_count = 0`, `entries_amount = 0`, `message` порожнє, стан «Не виконано» (К5 — «Не потрібен» за періодичністю).
4. Подвійне клацання по кроку відкриває звіт «Журнал проводок» з відбором за документом і кодом кроку (`step_journal_filters(doc, step)`).

## Тести
- [x] `test_fixed_six_steps_validated` — документ з 5 рядками або перестановкою → помилка складу кроків.
- [x] `test_record_done_sets_counters` — `record_step_result(.., K1, done, 3, 1500.00, [])` → `entries_count = 3`, `entries_amount = 1500.00`, `executed_at` заповнено.
- [x] `test_messages_joined_per_line` — два попередження → `message` з двома рядками.
- [x] `test_closing_state_recalculated` — К0 `done`, К1 `error` → `closing_state = error`.
- [x] `test_reset_from_step` — `reset_steps(doc, from_step=К3)` скидає К3–К5, К0–К2 лишаються.
- [x] `test_reset_zeroes_counters` — після скидання `entries_count = 0`, `message` порожнє.
- [x] `test_users_cannot_add_rows` — спроба додати рядок через форму відхиляється.
- [x] `test_step_journal_filters` — `step_journal_filters(doc, К2)` = {registrar: doc.name, rule_code: "К2"}.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Виконання кроків — BUH-112…118.
