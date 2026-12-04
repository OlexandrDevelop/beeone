---
id: BUH-015
title: Ф2 «Фінансові результати» — каркас звіту «Income Statement F2»: параметри, колонки
kind: structure
docs: бухоблік/звіт-ф2-фінансові-результати.md
sections: Призначення; Параметри і відбори; Групування; Колонки (показники)
depends: BUH-052, BUH-005, BUH-006
needs: компанія/організації.md
files: beeone_app/ledger/report/income_statement_f2/income_statement_f2.py, beeone_app/ledger/report/income_statement_f2/income_statement_f2.js, beeone_app/ledger/report/income_statement_f2/income_statement_f2.json, beeone_app/ledger/platform.py
tests: beeone_app/tests/ledger/test_buh_015_f2_structure.py
---

# Ф2 «Фінансові результати» — каркас звіту «Income Statement F2»: параметри, колонки

## Мета
Є звіт «Фінансова звітність: Ф2» з параметрами й колонками.

## Що зробити
1. Звіт `Income Statement F2` (script report), ролі Бухгалтер, Керівник; `DESK`.
2. Параметри: `organization` (одна, що веде бухоблік; RLS), `report_date` (31.03 — I квартал, 30.06 — півріччя, 30.09 — 9 місяців, 31.12 — рік; період — з 1 січня до цієї дати; за замовчуванням кінець останнього завершеного кварталу), `statement_form` (з `Ledger Policy`), `unit` («тис. грн»/«грн», за замовчуванням «тис. грн»).
3. Колонки: `line_name`, `line_code`, `current` (за 01.01–`report_date`), `previous` (за той самий період попереднього року).
4. Структура форми фіксована: I Фінансові результати, II Сукупний дохід, III Елементи операційних витрат, IV Розрахунок показників прибутковості акцій (рядки 2600–2650 не заповнюються).
5. `period_label(report_date)`: «I квартал», «півріччя», «9 місяців», «рік» + рік. Поведінка параметрів — як у Ф1 (форма з параметрів бухобліку на звітну дату) — BUH-160.

## Тести
- [x] `test_report_registered` — звіт існує з ролями.
- [x] `test_period_labels` — 31.03.2026 → «I квартал 2026»; 30.06 → «півріччя 2026»; 30.09 → «9 місяців 2026»; 31.12 → «рік 2026».
- [x] `test_period_range` — `report_date = 2026-06-30` → поточний період 01.01.2026–30.06.2026, попередній 01.01.2025–30.06.2025.
- [x] `test_report_date_only_quarter_end` — `report_date = 2026-05-31` → «Звітна дата має бути кінцем кварталу».
- [x] `test_unit_default` — «тис. грн».
- [x] `test_columns` — колонки `line_name`, `line_code`, `current`, `previous`.
- [x] `test_section_iv_not_filled` — рядків 2600–2650 у звіті немає.
- [x] `test_access_denied` — користувач без ролі — `PermissionError`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Рядки — BUH-161, BUH-162; обчислення — BUH-163…168.
