---
id: BUH-006
title: Перерахування бухобліку — 7 переліків з перекладом
kind: structure
docs: бухоблік/перерахування.md
sections: Усі розділи (7 перерахувань)
depends: FND-001, FND-008
files: beeone_app/ledger/enums.py, beeone_app/ledger/translations/uk.csv, beeone_app/tests/factories/ledger.py
tests: beeone_app/tests/ledger/test_buh_006_enums_structure.py
---

# Перерахування бухобліку — 7 переліків з перекладом

## Мета
У `beeone_app/ledger/enums.py` визначені 7 перерахувань бухобліку (значення — англійські ідентифікатори, переклад українською), якими користуються поля `Select` решти задач.

## Що зробити
1. У `enums.py` для кожного перерахування — константа-кортеж `(ідентифікатор, українська назва)` і рядок опцій для `Select` (`\n`-розділені ідентифікатори): `ACCOUNT_KIND` = active/Активний, passive/Пасивний, active_passive/Активно-пасивний; `ENTRY_SIDE` = debit/Дебет, credit/Кредит; `STATEMENT_FORM` = full/«Повна (НП(С)БО 1)», small/«Мала (НП(С)БО 25, форми 1-м, 2-м)», micro/«Мікро (НП(С)БО 25, форми 1-мс, 2-мс)»; `RESULT_CLOSING_PERIOD` = month/Щомісяця, quarter/Щокварталу, year/Щороку; `CLOSING_STEP` = check/Перевірка, cost_adjustment/Коригування собівартості, fx_revaluation/Курсові різниці, production_costs/Розподіл виробничих витрат, close_income_expense/Закриття доходів і витрат, close_result/Закриття рахунку 79; `CLOSING_STEP_STATE` = pending/Не виконано, done/Виконано, warning/Виконано з попередженнями, error/Помилка, skipped/Не потрібен; `EXPENSE_ELEMENT` = materials/Матеріальні затрати, labour/Витрати на оплату праці, social/Відрахування на соціальні заходи, depreciation/Амортизація, other/Інші операційні витрати; `ACCOUNT_PURPOSE` = stock/Запаси, revenue/Дохід від реалізації, cost_of_sales/Собівартість реалізації, consigned_stock/Запаси, передані на комісію, settlements/Розрахунки з контрагентом, advances/Аванси за розрахунками, income_expense/Доходи і витрати за статтею, payroll_expense/Витрати на оплату праці.
2. Допоміжні функції `label(enum, value)` (українська назва) і `options(enum)`.
3. `uk.csv`: переклад кожної назви (ключ — ідентифікатор значення, переклад — українська назва з переліку).
4. Значення за замовчуванням: `RESULT_CLOSING_PERIOD` — `month`; `EXPENSE_ELEMENT` — `other`.

## Тести
- [x] `test_account_kind_values` — `ACCOUNT_KIND` містить рівно `active`, `passive`, `active_passive` у цьому порядку.
- [x] `test_entry_side_values` — `ENTRY_SIDE` = `debit`, `credit`; `label(ENTRY_SIDE, "debit") == "Дебет"`.
- [x] `test_statement_form_labels` — `label(STATEMENT_FORM, "small") == "Мала (НП(С)БО 25, форми 1-м, 2-м)"`; три значення.
- [x] `test_result_closing_period_default_month` — значення `month`, `quarter`, `year`; значення за замовчуванням `month`.
- [x] `test_closing_step_six_values` — шість кроків у порядку check, cost_adjustment, fx_revaluation, production_costs, close_income_expense, close_result.
- [x] `test_closing_step_state_values` — п'ять станів pending, done, warning, error, skipped.
- [x] `test_expense_element_default_other` — п'ять елементів; значення за замовчуванням `other`.
- [x] `test_account_purpose_eight_values` — вісім призначень; `label(ACCOUNT_PURPOSE, "consigned_stock") == "Запаси, передані на комісію"`.
- [x] `test_options_string` — `options(ENTRY_SIDE) == "debit\ncredit"`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Поля `Select`, що користуються переліками, створюють задачі `structure` відповідних об'єктів.
