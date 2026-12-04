---
id: BUH-106
title: Операція (бухгалтерська) — команди «Сторнувати» і «Заповнити за шаблоном»
kind: basis
docs: бухоблік/операція-бухгалтерська.md
sections: Введення на підставі (команда «Сторнувати»); Відкриті питання (Заповнити за шаблоном)
depends: BUH-105
needs: компанія/організації.md, компанія/нумерація.md, зарплата/співробітники.md, компанія/користувачі.md, компанія/валюти.md
files: beeone_app/ledger/platform.py, beeone_app/ledger/doctype/ledger_operation/ledger_operation_basis.py, beeone_app/ledger/doctype/ledger_operation/ledger_operation.js
tests: beeone_app/tests/ledger/test_buh_106_ledger_operation_commands.py
---

# Операція (бухгалтерська) — команди «Сторнувати» і «Заповнити за шаблоном»

## Мета
З проведеної операції можна створити сторно, а нову операцію заповнити рядками раніше проведеної.

## Що зробити
1. `storno(name)` (whitelisted, команда «Сторнувати» у формі проведеного документа): створює нову операцію тієї ж організації з тими самими рядками, де `amount`, `qty_dr`, `qty_cr`, `currency_amount_dr`, `currency_amount_cr` помножені на −1; `operation_content = "Сторно: {зміст}"`; дата й час поточні; нова операція не проводиться автоматично. Інших введень на підставі немає (`BASIS` порожній).
2. Команда «Заповнити за шаблоном» (відкриті питання: «додається»): `fill_from_template(doc, source)` копіює рядки і `operation_content` з вибраної раніше проведеної операції цієї ж організації (шаблон = попередня операція). Рішення: окремого довідника типових операцій в описі й переліку об'єктів немає, тому шаблоном є існуюча операція; найближче за результатом до BAS.

## Тести
- [x] `test_storno_negates_amounts` — операція 1000,00 з `qty_dr = 5` → сторно: `amount = -1000.00`, `qty_dr = -5`.
- [x] `test_storno_content` — зміст «Нарахування податку» → «Сторно: Нарахування податку».
- [x] `test_storno_keeps_accounts_and_subconto` — рахунки й субконто рядків ідентичні.
- [x] `test_storno_new_draft_current_date` — нова операція — чернетка з поточною датою.
- [x] `test_storno_only_for_submitted` — сторно чернетки → помилка «Документ не проведено» (текст платформи).
- [x] `test_storno_posts_negative_entries` — проведення сторно дає в регістрі від'ємні суми; ОСВ нетто = 0.
- [x] `test_template_copies_rows` — `fill_from_template` переносить усі рядки і зміст.
- [x] `test_template_other_org_rejected` — операція іншої організації не пропонується.
- [x] `test_no_basis_entries` — `BASIS` модуля не містить записів для `Ledger Operation`.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Решта введень на підставі відсутні.
