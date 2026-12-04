---
id: BUH-202
title: Правила проводок — А4: борг і аванс з рухів регістрів розрахунків
kind: posting
docs: бухоблік/проводки-документів.md
sections: Кроки алгоритму › А4. Борг і аванс
depends: BUH-016, BUH-046, BUH-201
needs: взаєморозрахунки/регістр-розрахунки-з-покупцями.md, взаєморозрахунки/регістр-розрахунки-з-постачальниками.md
files: beeone_app/ledger/postings/settlements.py
tests: beeone_app/tests/ledger/test_buh_202_posting_a4_debt_advance.py
---

# Правила проводок — А4: борг і аванс з рухів регістрів розрахунків

## Мета
Кожному руху регістрів розрахунків з покупцями/постачальниками відповідає проводка на рахунок розрахунків або авансів.

## Що зробити
1. `settlements.entries_from_movements(doc, register, side_map)`: читає рухи документа регістрів `Customer Settlements` і `Supplier Settlements` (поля `settlement_type` — «Борг»/«Аванс», `settlement_document`, `counterparty`, `contract`, `amount`, `amount_currency`); для руху типу «Борг» — рахунок `РО(розрахунки, договір)`, для «Аванс» — `РО(аванси, договір)` (BUH-046, з `currency=True` для договору у валюті); субконто (К = counterparty; Д = contract; ДР = `settlement_document` руху).
2. Напрям проводки (яка сторона — розрахунки/аванси) задає правило документа (`side_map`), А4 лише розподіляє суму: бухоблік не рахує борг/аванс вдруге. Сума — `amount` руху (А3: гривня), валютна сума — `amount_currency` для валютних рахунків; валюта — з договору.
3. Один рух = одна проводка; нульові суми пропускаються.

## Тести
- [x] `test_debt_movement_to_settlement_account` — рух «Борг» покупця 1200,00 за договором в UAH → рахунок 361 із субконто (контрагент, договір, документ).
- [x] `test_advance_movement_to_advance_account` — рух «Аванс» → 681 для покупця, 371 для постачальника.
- [x] `test_supplier_debt_631` — рух «Борг» постачальнику → 631.
- [x] `test_currency_contract_uses_currency_accounts` — договір у USD: борг → 362, борг постачальнику → 632; `currency_amount` = `amount_currency`.
- [x] `test_advance_currency_accounts` — аванс покупця у USD → 681 (валютний), аванс постачальнику → 371.
- [x] `test_settlement_document_subconto` — ДР = документ розрахунків руху, а не поточний документ, якщо рух гасить інший документ.
- [x] `test_split_payment_two_entries` — оплата 1000 = борг 700 + аванс 300 → дві проводки: 700 на 361, 300 на 681.
- [x] `test_zero_movement_skipped` — рух з нулем не дає проводки.
- [x] `test_account_from_register_override` — запис регістру «Рахунки обліку» для договору перевизначає 361 на користувацький субрахунок.
- [x] `test_other_contract_kind_sign` — договір «Інше», дебіторська → 377, кредиторська → 685.
- [x] `test_no_second_calculation` — при зміні регістру розрахунків після проведення проводка не перераховується без перепроведення.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Курсова різниця — BUH-203.
