---
id: BUH-119
title: Закриття періоду — друкована форма «Довідка-розрахунок закриття періоду»
kind: print
docs: бухоблік/закриття-періоду.md
sections: Друковані форми
depends: BUH-118
needs: компанія/відповідальні-особи.md
files: beeone_app/ledger/print_format/closing_statement/closing_statement.json, beeone_app/ledger/print_format/closing_statement/closing_statement.html, beeone_app/ledger/print_format/closing_statement/closing_statement.py
tests: beeone_app/tests/ledger/test_buh_119_period_closing_print.py
---

# Закриття періоду — друкована форма «Довідка-розрахунок закриття періоду»

## Мета
Довідка по кожному кроку закриття з таблицею проводок, лише українською.

## Що зробити
1. Для кожного кроку: стан, кількість і сума проводок, таблиця проводок кроку (Дт, Кт, сума, зміст). Для К2 — валюта, сальдо у валюті, курс, різниця; для К4 і К5 — фінансовий результат за місяць. Підписи «Головний бухгалтер», «Виконавець» (`компанія/відповідальні-особи.md`). Мова — лише `uk`.

## Тести
- [x] `test_print_steps_listed` — у довідці шість блоків К0–К5 зі станами.
- [x] `test_print_entries_table` — блок К1 містить таблицю проводок Дт, Кт, сума, зміст.
- [x] `test_print_k2_currency_details` — блок К2 містить валюту, сальдо у валюті, курс, різницю.
- [x] `test_print_financial_result` — блоки К4/К5 показують фінансовий результат за місяць (різниця кредиту й дебету 79).
- [x] `test_print_signatures` — підписи присутні.
- [x] `test_print_ukrainian_only` — мова друку `uk` при мові інтерфейсу `en`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Інші задачі підсистеми (див. `depends`).
