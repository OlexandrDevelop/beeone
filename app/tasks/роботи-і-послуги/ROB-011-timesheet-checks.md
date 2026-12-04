---
id: ROB-011
title: Облік робочого часу — server checks
kind: checks
docs: роботи-і-послуги/облік-робочого-часу.md
sections: Перевірки при записі і проведенні
depends: ROB-007, ROB-005, FND-005
files: beeone_app/services/doctype/time_sheet_entry/time_sheet_entry.py
tests: beeone_app/tests/services/test_rob_011_time_checks.py
---

# Облік робочого часу — server checks

## Мета
Реалізувати визначений checks сценарій точно за `docs/роботи-і-послуги/облік-робочого-часу.md`, без зміни затверджених полів і формул.

## Що зробити
1. Server-side organization/employee/department required, активний employee на work_date, не closed customer_order, hours > 0 та сумарно за work_date <=24 (включно з іншими проведеними записами).
2. Включення `use_time_tracking` в обліковій політиці обов'язкове; feature off блокує запис, не приховує лише форму.
3. Закритий період, уже оплачений чи включений в проведений payroll час не допускає проведення/cancel/posted_edit.
4. Повідомлення й права з `Перевірки при записі і проведенні`.

## Тести
- [x] `test_required_header` — Без organization/employee/department → normative error.
- [x] `test_hours_daily_cap_including_other_docs` — 15 + 10 год на одній даті і Employee => reject.
- [x] `test_employee_not_working_at_date` — Звільнений співробітник на work_date → error.
- [x] `test_closed_order_rejected` — Закрите замовлення не можна списати.
- [x] `test_feature_flag_off` — use_time_tracking=false → error.
- [x] `test_payroll_locked_time` — Включені в payroll години не змінюються.
- [x] `test_closed_period` — Закритий період не допускає cancel.

## Критерії готовності
- Кожен наведений тест має конкретні вхідні дані, expected/actual і negative side effects; усі тести `tests` пройдені в зазначеному commit.
- Рецензент виконав повний набір тестів і підтвердив відповідність нормативним розділам `docs/`; одні лише чекбокси не означають PASS.

## Поза межами
Рухи ROB-012.
