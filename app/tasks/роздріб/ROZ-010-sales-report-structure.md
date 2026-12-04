---
id: ROZ-010
title: Звіт «Роздрібні продажі» — каркас: Script Report Retail Sales Report, параметри, права
kind: structure
docs: роздріб/звіт-роздрібні-продажі.md
sections: Призначення; Параметри і відбори; Права
depends: ROZ-001, ROZ-006, ROZ-007, ROZ-008, ROZ-009, ROZ-005, FND-003, FND-007, FND-008, FND-010
needs: продажі/регістр-продажі.md, гроші/регістр-розрахунки-з-еквайрерами.md, компанія/організації.md, компанія/структурні-одиниці.md, номенклатура/номенклатура.md
files: beeone_app/retail/report/retail_sales_report/retail_sales_report.json, beeone_app/retail/report/retail_sales_report/retail_sales_report.py, beeone_app/retail/report/retail_sales_report/retail_sales_report.js, beeone_app/retail/platform.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_010_sales_report_structure.py
---

# Звіт «Роздрібні продажі» — каркас: Script Report Retail Sales Report, параметри, права

## Мета
Існує звіт `Retail Sales Report` на `report_engine` з параметрами відбору та доступом; колонки й варіанти — наступні задачі.

## Що зробити
1. Звіт `Retail Sales Report` (Script Report, модуль `retail`, ролі «Бухгалтер», «Керівник», «Касир» (лише свої каси за RLS)). Запис у `DESK`.
2. Параметри (`filters`): `organization` (Link `Organization`, reqd, за замовчуванням основна), `date_from` (Date, reqd, початок поточного місяця), `date_to` (Date, reqd, сьогодні), `store` (Link `Business Unit`, тип «Роздрібний магазин»), `pos_register` (Link `POS Register`), `cashier` (Link `User`), `shift` (Link `POS Shift`), `payment_kind` (Select готівка/картка), `item` (Link `Item`), `show_returns` (Check, default 1).
3. `execute(filters)` повертає порожню таблицю з колонками-заглушками, поки не реалізовані ROZ-190…; перевірка параметрів — ROZ-191.

## Тести
- [x] `test_report_registered` — звіт `Retail Sales Report` існує, `ref_doctype`/модуль `retail`, тип Script Report.
- [x] `test_filters_defined` — у `retail_sales_report.js` оголошені фільтри з п. 2 з типами й `reqd` для `organization`, `date_from`, `date_to`.
- [x] `test_default_period` — за фіксованої дати 2026-03-15 `date_from == "2026-03-01"`, `date_to == "2026-03-15"`.
- [x] `test_roles` — «Касир», «Бухгалтер», «Керівник» мають доступ; роль «Менеджер з продажу» — ні.
- [x] `test_desk_registered` — звіт у `DESK` розділу «Роздріб».
- [x] `test_empty_result_ok` — `execute({"organization": org, "date_from": "2026-03-01", "date_to": "2026-03-15"})` повертає кортеж `(columns, data)` без помилки.

## Поза межами
Колонки, групування, варіанти, оформлення — ROZ-190…ROZ-193.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
