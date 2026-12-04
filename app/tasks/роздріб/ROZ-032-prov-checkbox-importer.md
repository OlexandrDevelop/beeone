---
id: ROZ-032
title: Провайдер Checkbox — ReceiptImporter: нормалізація чеків і Z-звітів
kind: integration
docs: роздріб/перерахування.md, роздріб/фіскальні-пристрої.md
sections: Перерахування › Провайдер фіскалізації (ReceiptImporter); Фіскальні пристрої › Призначення
depends: ROZ-031
files: beeone_app/retail/fiscal/checkbox_importer.py
tests: beeone_app/tests/retail/test_roz_032_prov_checkbox_importer.py
---

# Провайдер Checkbox — ReceiptImporter: нормалізація чеків і Z-звітів

## Мета
`CheckboxImporter(ReceiptImporter)` переводить відповіді Checkbox у нейтральний вигляд платформи (копійки, тисячні) без мережі.

## Що зробити
1. `normalize_receipt(raw)`: вхід `{"id", "type": "SELL"|"RETURN", "fiscal_code", "fiscal_date", "shift": {"id"}, "total_sum", "payments": [{"type": "CASH"|"CASHLESS", "value"}], "goods": [{"good": {"code"}, "quantity", "price"}]}` → `{id, kind: sell|return, shift, fiscal_code, fiscal_datetime, total, payments: {cash, card}, goods: [{code, quantity, price}]}`; `SELL`→`sell`, `RETURN`→`return`; інший тип — `FiscalError("Receipt {id}: unknown type {type}")`; невідомий вид оплати — `FiscalError("Receipt {id}: unknown payment {type}")`.
2. `normalize_z_report(raw)`: `{"id", "serial", "shift": {"opened_at", "closed_at"}, "payments": [{"type", "sell_sum", "return_sum"}]}` → `{id, serial, opened_at, closed_at, sell_cash, sell_card, return_cash, return_card}`.
3. Реєстрація в `registry.IMPORTERS["checkbox"]`.

## Тести
- [x] `test_normalize_sell_receipt` — чек `r-1`, `CASH 1000`, `CASHLESS 1500`, `total_sum 2500`, товар `A1` кількість 2000 ціна 1250 → `kind == "sell"`, `payments == {"cash": 1000, "card": 1500}`, `goods == [{"code": "A1", "quantity": 2000, "price": 1250}]`, `shift == "SH-1"`.
- [x] `test_normalize_return_receipt` — `type = "RETURN"` → `kind == "return"`.
- [x] `test_unknown_type_rejected` — `type = "SERVICE_IN"` → «Receipt r-2: unknown type SERVICE_IN».
- [x] `test_unknown_payment_rejected` — `type = "VOUCHER"` → «Receipt r-3: unknown payment VOUCHER».
- [x] `test_missing_payment_kind_defaults_zero` — лише `CASH` → `card == 0`.
- [x] `test_normalize_z_report` — продажі `CASH 10000/500`, `CASHLESS 7000/0` → `sell_cash=10000, return_cash=500, sell_card=7000, return_card=0`, `serial`, `opened_at`, `closed_at`.
- [x] `test_registered` — `resolve_importer("checkbox")` повертає `CheckboxImporter`.

## Поза межами
Завантаження чеків у документи — окрема обробка, не входить до першої версії.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
