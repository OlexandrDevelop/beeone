---
id: ROZ-034
title: Провайдер Вчасно.Каса — ReceiptImporter: нормалізація чеків і Z-звітів
kind: integration
docs: роздріб/перерахування.md, роздріб/фіскальні-пристрої.md
sections: Перерахування › Провайдер фіскалізації (ReceiptImporter)
depends: ROZ-033
files: beeone_app/retail/fiscal/vchasno_importer.py
tests: beeone_app/tests/retail/test_roz_034_prov_vchasno_importer.py
---

# Провайдер Вчасно.Каса — ReceiptImporter: нормалізація чеків і Z-звітів

## Мета
`VchasnoImporter(ReceiptImporter)` переводить відповіді «Вчасно.Каса» у нейтральний вигляд платформи.

## Що зробити
1. `normalize_receipt(raw)`: вхід `{"id", "doctype": 1|2, "fiscal_code", "fiscal_datetime", "shift_id", "sum", "pays": [{"type": 0|1, "sum"}], "rows": [{"code", "cnt", "price"}]}` → нейтральний вигляд (`doctype 1`→`sell`, `2`→`return`; інакше `FiscalError("Receipt {id}: unknown type {doctype}")`; `pays.type` не 0/1 → `FiscalError("Receipt {id}: unknown payment {type}")`).
2. `normalize_z_report(raw)`: `{"id", "serial", "opened_at", "closed_at", "sell": {"cash", "card"}, "return": {"cash", "card"}}` → `{id, serial, opened_at, closed_at, sell_cash, sell_card, return_cash, return_card}`.
3. Реєстрація в `registry.IMPORTERS["vchasno_kasa"]`.

## Тести
- [x] `test_normalize_sell` — `doctype 1`, `pays [{0, 1000}, {1, 1500}]`, `sum 2500` → `kind sell`, `payments {"cash": 1000, "card": 1500}`.
- [x] `test_normalize_return` — `doctype 2` → `kind return`.
- [x] `test_unknown_doctype` — `doctype 7` → «Receipt v-1: unknown type 7».
- [x] `test_unknown_payment` — `type 5` → «Receipt v-2: unknown payment 5».
- [x] `test_goods_mapping` — `rows [{code: "A1", cnt: 2000, price: 1250}]` → `goods [{"code": "A1", "quantity": 2000, "price": 1250}]`.
- [x] `test_normalize_z_report` — `sell {cash: 10000, card: 7000}`, `return {cash: 500, card: 0}` → відповідні чотири суми.
- [x] `test_registered`.

## Поза межами
Завантаження імпортованих чеків у документи.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
