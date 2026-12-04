---
id: BUH-009
title: Закриття періоду (бухоблік) — DocType «Ledger Period Closing» і ТЧ «Кроки»
kind: structure
docs: бухоблік/закриття-періоду.md
sections: Призначення; Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Права
depends: BUH-004, BUH-005, BUH-006, FND-006, FND-007
needs: компанія/організації.md, компанія/нумерація.md, зарплата/співробітники.md, фінанси/закриття-місяця.md
files: beeone_app/ledger/doctype/ledger_period_closing/ledger_period_closing.json, beeone_app/ledger/doctype/ledger_period_closing/ledger_period_closing.py, beeone_app/ledger/doctype/ledger_period_closing_step/ledger_period_closing_step.json, beeone_app/ledger/platform.py, beeone_app/tests/factories/ledger.py
tests: beeone_app/tests/ledger/test_buh_009_period_closing_structure.py
---

# Закриття періоду (бухоблік) — DocType «Ledger Period Closing» і ТЧ «Кроки»

## Мета
Є документ «Закриття періоду» з ТЧ кроків К0–К5, нумерацією «ЗПБ-» і правами.

## Що зробити
1. DocType `Ledger Period Closing` (`HiveFirmDocument`, submittable, нумерація `Numbering Setting`: префікс організації + «ЗПБ-» + лічильник, скидання щороку): `organization` (Link `Organization`, обов'язкове), `period` (Date, перше число місяця, обов'язкове), `posting_date`, `posting_time` (розрахункові: останній день `period`, 23:59:59), `closing_state` (Select `CLOSING_STEP_STATE`, розрахункове), `responsible` (Link `Employee`), `owner`, `comment`. Один проведений документ на організацію і місяць. Копіювання заборонене.
2. Дочірній DocType `Ledger Period Closing Step` (ТЧ `steps`): `step` (Select `CLOSING_STEP`, обов'язкове), `state` (Select `CLOSING_STEP_STATE`, обов'язкове), `entries_count` (Int 6), `entries_amount` (Currency 15,2), `message` (Text), `executed_at` (Datetime); `idx` автоматичний.
3. `closing_state` = найгірший стан кроків (Помилка > Не виконано > Виконано з попередженнями > Виконано; «Не потрібен» не враховується) — функція `worst_state(states)` у `beeone_app/ledger/closing/__init__.py`.
4. Права: виконання і скасування — Бухгалтер; перегляд — Бухгалтер, Керівник. `POSTED_EDITABLE` не включає документ (перепроведення — командою закриття). `DESK`, фабрика `make_ledger_period_closing(**values)`.

## Тести
- [x] `test_header_fields` — шапка має поля з таблиці «Поля шапки».
- [x] `test_steps_child_fields` — ТЧ `steps` має колонки `step`, `state`, `entries_count`, `entries_amount`, `message`, `executed_at`.
- [x] `test_numbering_zpb` — номер організації має вигляд `<префікс>ЗПБ-000001`, лічильник скидається щороку.
- [x] `test_worst_state_order` — `worst_state([done, warning])` = warning; `[done, error, pending]` = error; `[done, pending]` = pending; `[skipped, done]` = done; `[skipped]` = skipped.
- [x] `test_copy_forbidden` — копіювання документа заборонено.
- [x] `test_permissions` — Бухгалтер проводить; Керівник лише читає.
- [x] `test_not_in_posted_editable` — документ відсутній у `POSTED_EDITABLE`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Заповнення — BUH-110/111; кроки — BUH-112…117; проведення — BUH-118.
