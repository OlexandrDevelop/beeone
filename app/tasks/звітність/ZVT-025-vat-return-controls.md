---
id: ZVT-025
title: Декларація ПДВ — контрольні співвідношення VAT-1…VAT-7
kind: checks
docs: звітність/декларація-пдв.md
sections: Контрольні співвідношення; Перевірка правильності; Додатки
depends: ZVT-024, ZVT-010, FND-005
files: beeone_app/tax_reporting/report/vat_return/vat_return.py
tests: beeone_app/tests/tax_reporting/test_zvt_025_vat_controls.py
---

# Декларація ПДВ — контрольні співвідношення VAT-1…VAT-7

## Мета
Реалізувати один визначений сценарій за «Контрольні співвідношення; Перевірка правильності; Додатки» у `docs/звітність/декларація-пдв.md` без змін нормативних ідентифікаторів, інших модулів та невизначених технічних рішень.

## Що зробити
1. Реалізувати VAT-1 (сума liability attachments), VAT-2 (credit attachments), VAT-3 (TIN), VAT-4 (17/18 exclusivity), VAT-5 (bookkeeping reconciliation warning), VAT-6 (deadline registration warning), VAT-7 (перекриття періодів).
2. Розділити blocking error та warning, не видавати VAT return для подання при blocking error; друк для огляду можливий окремо.
3. Контрольна звірка рядок17−18=10.1−16; manual adjustments audit.
4. Не вважати самі test names перевіркою: кожен із семи контрольних кодів має окремий позитивний та негативний кейс.

## Тести
- [x] `test_vat1_liabilities_reconcile` — VAT-1 mismatch => blocking.
- [x] `test_vat2_credit_reconcile` — VAT-2 mismatch => blocking.
- [x] `test_vat3_tin_missing` — Без ІПН в додатку => blocking із reference source.
- [x] `test_vat4_exclusive_rows` — 17 і 18 ненульові одночасно => blocking.
- [x] `test_vat5_accounts_difference_warning` — Розбіжності 643/644 => warning, без перекриття фінансових даних.
- [x] `test_vat6_unregistered_warning` — Неподана/нереєстрована ПН у граничний термін => warning.
- [x] `test_vat7_period_overlap` — Декларації за перекритий період => blocking.
- [x] `test_vat_rows_identity` — 17−18=10.1−16 завжди для затверджених формул.

## Критерії готовності
- Усі тести зазначеного файлу `tests` фактично зелені; позначка `[x]` без результату запуску не є доказом.
- Кожне правило має позитивний і негативний тест; не змінювати назви полів, податкові схеми та права без погодженої зміни `docs/`.
- Перевірка в повному наборі `dev/test-all.sh` виконується рецензентом; незалежний review і зафіксований commit є обов'язковими.

## Поза межами
XML/Д1/Д5 ZVT-026.
