---
id: BUH-052
title: Регістр «Бухгалтерський» — функції читання (обороти, сальдо, проводки, кореспонденція)
kind: report
docs: бухоблік/регістр-бухгалтерський.md
sections: Типові запити; Призначення (читання лише через accounting_query)
depends: BUH-050, BUH-051
needs: компанія/організації.md, компанія/валюти.md
files: beeone_app/ledger/queries.py
tests: beeone_app/tests/ledger/test_buh_052_ledger_query_layer.py
---

# Регістр «Бухгалтерський» — функції читання (обороти, сальдо, проводки, кореспонденція)

## Мета
Усі звіти й кроки закриття читають регістр через єдині обгортки над `accounting_query`.

## Що зробити
1. `beeone_app/ledger/queries.py`: `turnover(organization, accounts, date_from, date_to, levels=(), currency=False)` → `acc_turnover` (обороти Дт/Кт, кількість, валюта за період, до 3 рівнів субконто і валюти); `balance(organization, accounts, on_date, levels=())` → `acc_balance` (сальдо на кінець дня); `entries(organization, account, date_from, date_to, limit)` → `acc_entries`; `corr_turnover(organization, account, date_from, date_to)` → `acc_corr_turnover` (з записів); `entry_balances(organization, accounts, on_date)` → `acc_entry_balances` (сальдо з видами субконто, розгорнуте).
2. Період ділиться на цілі місяці (з підсумків) і крайові дні (із записів) — перевіряється тим, що результат збігається з прямою сумою записів.
3. Реалізація не пише SQL до `Ledger Entry` в обхід `accounting_query`.

## Тести
- [x] `test_turnover_full_months` — проводки в березні 2026 (Дт 301 Кт 702: 1000, 500) → `turnover(org, [301], 2026-03-01, 2026-03-31)` дебет 1500.
- [x] `test_turnover_partial_month_uses_entries` — період 2026-03-10…2026-03-20: враховано лише проводки цих днів.
- [x] `test_balance_on_date` — сальдо 301 на 2026-03-15 = дебет 1500 мінус кредит 300 за проведеними до цієї дати.
- [x] `test_turnover_by_subconto_level` — розріз за субконто 1 (контрагент) 361: два контрагенти → два рядки.
- [x] `test_entries_limit` — `entries(..., limit=2)` повертає 2 проводки.
- [x] `test_corr_turnover` — Дт 902 Кт 281 800 і Дт 902 Кт 282 200 → кореспонденція 902: 281 → 800, 282 → 200.
- [x] `test_entry_balances_expanded_saldo` — 361: контрагент А дебет 100, контрагент Б кредит 40 → розгорнуте сальдо дебет 100 / кредит 40, а не згорнуте 60.
- [x] `test_quantity_in_turnover` — 281 кількість Дт 5, Кт 2 → кількісні обороти 5 і 2.
- [x] `test_currency_turnover` — 302 валютні обороти за USD.
- [x] `test_other_organization_excluded` — проводки іншої організації не потрапляють.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Побудова звітів — BUH-100…; закриття — BUH-1xx.
