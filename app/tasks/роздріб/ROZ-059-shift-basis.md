---
id: ROZ-059
title: Зміна РРО — введення на підставі: Звіт про роздрібні продажі та Службове внесення/видача
kind: basis
docs: роздріб/зміна.md
sections: Введення на підставі
depends: ROZ-004, ROZ-008, ROZ-009, FND-007
files: beeone_app/retail/platform.py, beeone_app/retail/basis.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_059_pos_shift_basis.py
---

# Зміна РРО — введення на підставі: Звіт про роздрібні продажі та Службове внесення/видача

## Мета
З форми зміни створюються звіт про роздрібні продажі та службова операція з перенесеними реквізитами.

## Що зробити
Записи `BASIS` у `beeone_app/retail/platform.py`, методи у `beeone_app/retail/basis.py`:
1. `POS Shift → Retail Sales Report Doc` (`make_retail_report_from_shift`): `pos_register`, `shift`, `organization`, `store`, `warehouse` (з каси), `operation_kind = automated`, `period_from`/`period_to` = дати відкриття/закриття, Z-суми (`z_difference`), чеки зміни; умова `when`: зміна закрита і звіту ще немає.
2. `POS Shift → POS Cash Movement` (`make_cash_movement_from_shift`): `pos_register`, `shift`, `organization`, `cashier`, `currency`, `cash_box` = каса інкасації каси; `operation_kind = service_out` (інкасація), `amount` = модуль `cash_difference`, якщо він ≠ 0, інакше `expected_cash` зміни (сума різниці при закритті — рішення найближче до 1С:УНФ); `purpose` = «Інкасація виручки»; умова `when`: зміна `open`.
3. Кнопки «Створити на підставі» у формі зміни.

## Тести
- [x] `test_basis_entries_registered` — обидва записи в `BASIS`.
- [x] `test_report_from_closed_shift` — поля звіту заповнені з зміни: `operation_kind == "automated"`, `period_from` = дата відкриття.
- [x] `test_report_not_offered_for_open_shift` — `when` хибне для `open`.
- [x] `test_report_not_offered_if_exists` — після створення звіту команда недоступна.
- [x] `test_cash_movement_from_open_shift` — `pos_register`, `shift`, `cashier`, `cash_box` перенесені; `purpose == "Інкасація виручки"`; `operation_kind == "service_out"`.
- [x] `test_cash_movement_amount_is_difference_abs` — `cash_difference = -15.50` → `amount == 15.50`; при `cash_difference = 0`, `expected_cash = 1350` → `amount == 1350.00`.
- [x] `test_cash_movement_not_offered_for_closed_shift`.

## Поза межами
Автоматичне створення звіту при закритті — ROZ-155.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
