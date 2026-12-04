---
id: BUH-103
title: Операція (бухгалтерська) — кількість, валютна сума, сума, зміст, підсумок
kind: behavior
docs: бухоблік/операція-бухгалтерська.md
sections: Поведінка полів › Кількість Дт/Кт, Валюта і Валютна сума, Сума, Зміст проводки; Підсумки документа
depends: BUH-101, FND-004
needs: компанія/курси-валют.md, компанія/організації.md, компанія/нумерація.md, зарплата/співробітники.md, компанія/користувачі.md, компанія/валюти.md
files: beeone_app/ledger/doctype/ledger_operation/ledger_operation_form.py
tests: beeone_app/tests/ledger/test_buh_103_ledger_operation_amounts_behavior.py
---

# Операція (бухгалтерська) — кількість, валютна сума, сума, зміст, підсумок

## Мета
Кількість, валютна сума та сума рядка взаємопов'язані, підсумок документа перераховується.

## Що зробити
1. `on_change("entries.qty_dr")`: якщо Кт кількісний і `qty_cr = 0` → `qty_cr = qty_dr`; симетрично для `qty_cr`.
2. `on_change("entries.currency_amount_dr")` (і Кт): якщо `amount = 0` → `amount = round(currency_amount × курс / кратність, 2)` за курсом валюти на `posting_date` (`компанія/курси-валют.md`); `on_change("entries.currency_dr")` — те саме, якщо валютна сума заповнена.
3. `amount`: від'ємна допускається (сторно); при зміні — підсумок документа; червоний колір від'ємної (метадані).
4. `content`: порожній у новому рядку (у проводку йде `operation_content`); копіюється з оригіналу.
5. `@totals`: `document_amount = Σ entries.amount`; перерахунок після зміни `amount`, додавання, видалення, копіювання рядка і на сервері перед записом.
6. Валюта в рядку: `@choice` — валюта ≠ валюта обліку, без позначених на видалення; колонки видимі, якщо увімкнено облік у валютах.

## Тести
- [x] `test_qty_dr_copies_to_cr` — Дт 281, Кт 282, `qty_dr = 5` → `qty_cr = 5`.
- [x] `test_qty_not_overwritten_if_set` — `qty_cr = 3` уже заповнено → `qty_dr = 5` її не змінює.
- [x] `test_qty_cr_copies_to_dr` — симетрично.
- [x] `test_currency_amount_to_amount` — курс USD = 41,00, кратність 1, `currency_amount_dr = 100` → `amount = 4100.00`.
- [x] `test_currency_amount_with_multiplicity` — кратність 10, курс 410,00 за 10 одиниць, `currency_amount_dr = 100` → `amount = round(100 × 410.00 / 10, 2) = 4100.00`.
- [x] `test_amount_not_overwritten` — `amount = 500` заповнено → зміна валютної суми не змінює `amount`.
- [x] `test_currency_change_recalculates` — `currency_amount_dr = 100`, `amount = 0`, потім задано `currency_dr` → `amount` перераховано.
- [x] `test_negative_amount_allowed` — `amount = -200` приймається.
- [x] `test_document_amount_sum` — рядки 100,00 і 250,50 → `document_amount = 350.50`; після видалення першого — 250.50.
- [x] `test_document_amount_server_recalc` — документ вставлений через API з `document_amount = 1` має правильну суму після запису.
- [x] `test_currency_choice_excludes_base` — гривня не пропонується у `currency_dr`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Перевірки нульових сум — BUH-104.
