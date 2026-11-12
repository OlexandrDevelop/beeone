---
id: ROZ-036
title: Провайдер ПРРО ДПС — ReceiptImporter: нормалізація чеків і Z-звітів
kind: integration
docs: роздріб/перерахування.md, роздріб/фіскальні-пристрої.md
sections: Перерахування › Провайдер фіскалізації (ReceiptImporter)
depends: ROZ-035
files: hivefirm/retail/fiscal/dps_importer.py
tests: hivefirm/tests/retail/test_roz_036_prov_dps_importer.py
---

# Провайдер ПРРО ДПС — ReceiptImporter: нормалізація чеків і Z-звітів

## Мета
`DpsImporter(ReceiptImporter)` переводить документи ПРРО ДПС у нейтральний вигляд платформи.

## Що зробити
1. `normalize_receipt(raw)`: вхід `{"Id", "DocType": "Sale"|"Return", "FiscalCode", "FiscalDate", "ShiftId", "Total", "Pay": [{"Type": "Cash"|"Card", "Sum"}], "Rows": [{"Code","Qty","Price"}]}` → нейтральний вигляд; інший `DocType` — `FiscalError("Receipt {Id}: unknown type {DocType}")`; інший `Pay.Type` — `FiscalError("Receipt {Id}: unknown payment {Type}")`.
2. `normalize_z_report(raw)`: `{"ZNumber","SerialNumber","OpenedAt","ClosedAt","SellCash","SellCard","ReturnCash","ReturnCard"}` → `{id: ZNumber, serial, opened_at, closed_at, sell_cash, sell_card, return_cash, return_card}`.
3. Реєстрація `registry.IMPORTERS["dps_prro"]`.

## Тести
- [ ] `test_normalize_sale` — `Pay [Cash 1000, Card 1500]`, `Total 2500` → `kind sell`, `payments {"cash": 1000, "card": 1500}`, `shift == "D-1"`.
- [ ] `test_normalize_return` — `DocType "Return"` → `kind return`.
- [ ] `test_unknown_doctype` — `"ServiceIn"` → «Receipt d-1: unknown type ServiceIn».
- [ ] `test_unknown_payment` — `Type "Bonus"` → «Receipt d-2: unknown payment Bonus».
- [ ] `test_goods_mapping` — `Rows` → `goods [{"code": "A1", "quantity": 2000, "price": 1250}]`.
- [ ] `test_normalize_z_report` — `ZNumber "7"`, `SellCash 10000`, `ReturnCash 500` → `id == "7"`, відповідні суми.
- [ ] `test_registered`.

## Поза межами
Завантаження імпортованих чеків у документи.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
