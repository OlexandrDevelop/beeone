---
id: ROB-012
title: Облік робочого часу — проведення і скасування
kind: posting
docs: роботи-і-послуги/облік-робочого-часу.md
sections: Рухи по регістрах; Скасування проведення і повторне проведення
depends: ROB-007, ROB-005, ROB-011, FND-006
files: beeone_app/services/doctype/time_sheet_entry/time_sheet_entry.py
tests: beeone_app/tests/services/test_rob_012_time_posting.py
---

# Облік робочого часу — проведення і скасування

## Мета
Реалізувати визначений posting сценарій точно за `docs/роботи-і-послуги/облік-робочого-часу.md`, без зміни затверджених полів і формул.

## Що зробити
1. `make_movements()` створює 1 прихід per ТЧ `entries` у регістр відпрацьованого часу: organization, employee, department, hourly kind, work_kind/item, order, date, hours, is_billable.
2. Unpost видаляє рухи документа, лише якщо hours не використані в проведеному payroll; posted_edit atomic repost і не дозволяє зміну already paid.
3. Server-side transactional idempotency — повтор submit не створює подвійну оплату за час.
4. Не переписувати табель/зарплату напряму: ці підсистеми споживають регістр через власні tasks.

## Тести
- [x] `test_hourly_register_payload` — Два рядки дають два коректні рухи hourly з order/item/billable.
- [x] `test_ledger_not_changed` — Time entry не створює безпосередніх payroll movement.
- [x] `test_unpost_removes_rows` — Скасування відновлює нульовий рух за цим документом.
- [x] `test_repost_idempotent` — Подвійний submit/repost не дублює години.
- [x] `test_repost_paid_denied` — Якщо payroll уже використав години — зміна заблокована.

## Критерії готовності
- Кожен наведений тест має конкретні вхідні дані, expected/actual і negative side effects; усі тести `tests` пройдені в зазначеному commit.
- Рецензент виконав повний набір тестів і підтвердив відповідність нормативним розділам `docs/`; одні лише чекбокси не означають PASS.

## Поза межами
Зарплата і відрядні наряди обробляють споживання регістру окремо.
