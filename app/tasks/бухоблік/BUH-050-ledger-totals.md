---
id: BUH-050
title: Регістр «Бухгалтерський» — DocType «Ledger Totals», хук підсумків, перебудова
kind: processing
docs: бухоблік/регістр-бухгалтерський.md
sections: Структура (підсумки; відповідність для beeone_accounting_totals); Підсумки та продуктивність
depends: BUH-004
needs: компанія/організації.md, компанія/валюти.md
files: beeone_app/ledger/doctype/ledger_totals/ledger_totals.json, beeone_app/ledger/totals.py, beeone_app/ledger/platform.py, beeone_app/tests/factories/ledger.py
tests: beeone_app/tests/ledger/test_buh_050_ledger_totals.py
---

# Регістр «Бухгалтерський» — DocType «Ledger Totals», хук підсумків, перебудова

## Мета
Місячні підсумки проводок ведуться платформою за відповідністю колонок застосунку; їх можна перебудувати.

## Що зробити
1. DocType `Ledger Totals`: `period` (Date, перше число місяця), `organization`, `account`, `subconto_1..3` (Data), `currency`, `debit`, `credit`, `qty_debit`, `qty_credit`, `currency_debit`, `currency_credit`; ім'я рядка — хеш ключа (заповнює платформа).
2. `beeone_app/ledger/totals.py`: `accounting_totals_mapping()` повертає `{chart: "Ledger Account", organization: "organization", amount: "amount", account: {debit: "account_dr", credit: "account_cr"}, subconto: {debit: [subconto_dr_1..3], credit: [subconto_cr_1..3]}, quantity: {debit: "qty_dr", credit: "qty_cr"}, currency: {debit: "currency_dr", credit: "currency_cr"}, currency_amount: {debit: "currency_amount_dr", credit: "currency_amount_cr"}, totals: <колонки Ledger Totals>}`; у `platform.py`: `ACCOUNTING_TOTALS = {"Ledger Entry": "beeone_app.ledger.totals.accounting_totals_mapping"}`.
3. Субконто «лише обороти» (`turnover_only` у ТЧ рахунку) потрапляє в підсумки порожнім.
4. `rebuild_totals(organization=None, from_period=None)` викликає `accounting_totals.rebuild("Ledger Entry", organization, from_period)`; використовується обробкою «Перевірка регістрів» та після зміни `turnover_only`.

## Тести
- [x] `test_mapping_keys` — `accounting_totals_mapping()` містить усі ключі з опису; `account.debit == "account_dr"`.
- [x] `test_hook_registered` — `ACCOUNTING_TOTALS["Ledger Entry"]` зібрано хуком `beeone_accounting_totals`.
- [x] `test_totals_after_posting` — проводка Дт 301 Кт 702 на 1000,00 від 2026-03-10: в `Ledger Totals` `period = 2026-03-01`, `account = 301`, `debit = 1000`; для 702 `credit = 1000`.
- [x] `test_totals_two_months` — проводки в березні й квітні дають окремі рядки підсумків.
- [x] `test_quantity_totals` — проводка на 281 з `qty_dr = 5` → `qty_debit = 5`.
- [x] `test_turnover_only_subconto_empty` — 301 з субконто 2 «Статті руху» (лише обороти): `subconto_2` у підсумках порожнє.
- [x] `test_rebuild_restores_totals` — після ручного видалення рядків підсумків `rebuild_totals()` відновлює ті самі значення.
- [x] `test_reversal_negative_amount` — сторно (`amount = -200`) зменшує `debit` рахунку на 200.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Читання підсумків — BUH-052.
