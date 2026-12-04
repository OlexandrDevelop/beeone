---
id: BUH-132
title: Журнал проводок — поведінка параметрів (документ → блокування періоду)
kind: behavior
docs: бухоблік/звіт-журнал-проводок.md
sections: Параметри і відбори › Поведінка
depends: BUH-010
files: beeone_app/ledger/report/ledger_journal/ledger_journal.js, beeone_app/ledger/report/ledger_journal/ledger_journal_form.py
tests: beeone_app/tests/ledger/test_buh_132_journal_params_behavior.py
---

# Журнал проводок — поведінка параметрів (документ → блокування періоду)

## Мета
При виборі документа період і тип недоступні; при очищенні — доступні.

## Що зробити
1. Серверна функція `params_state(filters)` повертає доступність полів: якщо `registrar` заповнено — `date_from`, `date_to`, `registrar_type` недоступні (`read_only`), інакше доступні; клієнт застосовує її при зміні `registrar`.
2. При відкритті з «Рухів документа» і з кроку закриття періоду параметри заповнюються з контексту (`registrar`, `rule_code`).

## Тести
- [x] `test_registrar_disables_period` — `params_state({registrar: X})` → `date_from`, `date_to`, `registrar_type` read-only.
- [x] `test_clear_registrar_enables` — порожній `registrar` → усі доступні.
- [x] `test_open_from_document_movements` — `from_context("Ledger Operation", "БО-1")` повертає фільтри {registrar_type, registrar}.
- [x] `test_open_from_closing_step` — контекст кроку К2 → `registrar` = документ закриття, `rule_code = К2`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
