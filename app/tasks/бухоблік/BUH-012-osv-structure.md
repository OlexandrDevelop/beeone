---
id: BUH-012
title: ОСВ — каркас звіту «Ledger Trial Balance»: параметри, права
kind: structure
docs: бухоблік/звіт-осв.md
sections: Призначення; Параметри і відбори; Варіанти звіту (склад)
depends: BUH-052, BUH-002, BUH-006
needs: компанія/організації.md, компанія/структурні-одиниці.md
files: beeone_app/ledger/report/ledger_trial_balance/ledger_trial_balance.py, beeone_app/ledger/report/ledger_trial_balance/ledger_trial_balance.js, beeone_app/ledger/report/ledger_trial_balance/ledger_trial_balance.json, beeone_app/ledger/platform.py
tests: beeone_app/tests/ledger/test_buh_012_osv_structure.py
---

# ОСВ — каркас звіту «Ledger Trial Balance»: параметри, права

## Мета
Є звіт «Оборотно-сальдова відомість» з параметрами та значеннями за замовчуванням.

## Що зробити
1. Звіт `Ledger Trial Balance` (script report), ролі Бухгалтер, Керівник; `DESK`.
2. Параметри: `date_from` (перше число поточного місяця), `date_to` (останній день поточного місяця), `organizations` (основна організація користувача; лише ті, що ведуть бухоблік і доступні за RLS; кілька — зведена), `detail_level` (`Рахунки`/`Рахунки і субрахунки`, за замовчуванням «Рахунки і субрахунки»), `expanded_balance` (так), `off_balance` (ні), `by_currency` (ні), `with_quantity` (ні), `accounts` (список рахунків, порожньо = усі), `hide_empty` (так), `department` (відбір за субконто «Підрозділи»; Рішення: параметр є, хоч його немає в таблиці параметрів документа — підтверджено розділом «Відкриті питання»).
3. Швидкий вибір періоду: місяць, квартал, рік, з початку року (`period_presets(today)`).

## Тести
- [x] `test_report_registered` — звіт існує, ролі Бухгалтер, Керівник.
- [x] `test_defaults` — дати поточного місяця; `detail_level` = «Рахунки і субрахунки»; `expanded_balance = 1`; `hide_empty = 1`; `off_balance = 0`.
- [x] `test_period_presets` — на 2026-05-17: місяць 01.05–31.05, квартал 01.04–30.06, рік 01.01–31.12, з початку року 01.01–17.05.
- [x] `test_org_choice` — лише організації з бухобліком у періоді та доступні за RLS.
- [x] `test_department_param` — параметр `department` існує і приймає Business Unit типу «Підрозділ».
- [x] `test_access_denied` — користувач без ролі бухобліку — `PermissionError`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Поведінка параметрів — BUH-138; обчислення — BUH-139…142.
