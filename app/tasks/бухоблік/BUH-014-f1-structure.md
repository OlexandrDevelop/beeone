---
id: BUH-014
title: Ф1 «Баланс» — каркас звіту «Balance Sheet F1»: параметри, права
kind: structure
docs: бухоблік/звіт-ф1-баланс.md
sections: Призначення; Параметри і відбори; Групування; Колонки; Права (ролі звіту)
depends: BUH-052, BUH-005, BUH-006, FND-009
needs: компанія/організації.md, компанія/відповідальні-особи.md
files: beeone_app/ledger/report/balance_sheet_f1/balance_sheet_f1.py, beeone_app/ledger/report/balance_sheet_f1/balance_sheet_f1.js, beeone_app/ledger/report/balance_sheet_f1/balance_sheet_f1.json, beeone_app/ledger/platform.py
tests: beeone_app/tests/ledger/test_buh_014_f1_structure.py
---

# Ф1 «Баланс» — каркас звіту «Balance Sheet F1»: параметри, права

## Мета
Є звіт «Фінансова звітність: Ф1 Баланс» з параметрами й колонками; рядки наповнюють наступні задачі.

## Що зробити
1. Звіт `Balance Sheet F1` (script report), ролі Бухгалтер, Керівник; `DESK`.
2. Параметри: `organization` (одна, що веде бухоблік; RLS; основна організація користувача), `report_date` (кінець кварталу: лише 31.03, 30.06, 30.09, 31.12; за замовчуванням кінець останнього завершеного кварталу), `statement_form` (`STATEMENT_FORM`; за замовчуванням із `Ledger Policy` на звітну дату), `unit` (`тис. грн`/`грн`, за замовчуванням «тис. грн»).
3. Колонки: `line_name`, `line_code` (4 цифри), `opening` («На початок звітного року» — на 31 грудня попереднього року, кінець дня), `closing` («На кінець звітного періоду» — на `report_date`); формат — ціле (тис. грн) або 15,2 (грн); суми в рядках «Усього» і «Баланс» — за формулами.
4. Структура форми фіксована: актив (I Необоротні активи, II Оборотні активи, III Необоротні активи, утримувані для продажу), пасив (I Власний капітал, II Довгострокові зобов'язання і забезпечення, III Поточні зобов'язання і забезпечення, IV, V). Користувач групування не змінює.
5. Функція `last_completed_quarter_end(today)`.

## Тести
- [x] `test_report_registered` — звіт існує, ролі Бухгалтер, Керівник.
- [x] `test_report_date_default` — `on_date("2026-05-17")` → `report_date = 2026-03-31`; `on_date("2026-01-10")` → `2025-12-31`.
- [x] `test_report_date_only_quarter_end` — `report_date = 2026-04-30` → помилка «Звітна дата має бути кінцем кварталу».
- [x] `test_unit_default` — `unit` = «тис. грн».
- [x] `test_columns` — колонки `line_name`, `line_code`, `opening`, `closing`.
- [x] `test_single_org_only` — кілька організацій відхиляються; організація без бухобліку не пропонується.
- [x] `test_access_denied` — користувач без ролі — `PermissionError`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Поведінка параметрів — BUH-150; рядки — BUH-151, BUH-152; розрахунок — BUH-153…158.
