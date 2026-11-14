---
id: PDV-014
title: Податкова накладна — подання до ЄРПН і квитанції
kind: integration
docs: пдв/податкова-накладна.md
sections: Підписання і подання; Реєстрація в ЄРПН; Журнал поданих звітів
depends: PDV-005, PDV-012, PDV-013, ZVT-021, ZVT-022
files: hivefirm/vat/doctype/tax_invoice/tax_invoice.py, hivefirm/vat/integrations/erpn.py
tests: hivefirm/tests/vat/test_pdv_014_erpn_integration.py
---

# Податкова накладна — подання до ЄРПН і квитанції

## Мета
Реалізувати один визначений сценарій за «Підписання і подання; Реєстрація в ЄРПН; Журнал поданих звітів» у `docs/пдв/податкова-накладна.md` без змін нормативних ідентифікаторів, інших модулів та невизначених технічних рішень.

## Що зробити
1. ПН перетворюється на versioned XML через `звітність/xml-формати.md`, КЕП/подача лише через дозволений ZVT-021 integration, без зберігання приватного ключа в VAT.
2. Отримані квитанції прив'язуються до immutable signed_document у журналі, `erpn_status`, `erpn_reg_number`, `erpn_reg_date` оновлюються лише з перевірених подій.
3. Network timeout/retry і повтор квитанції не подають ПН вдруге, не змінюють VAT-регістр або номер invoice; реєстрація не фіксується до прийнятої квитанції.
4. Точні XSD, строки та юридичні сценарії перевіряються за актуальним зовнішнім профілем до production, не тверді константи у цьому завданні.

## Тести
- [ ] `test_erpn_submitted_xml_schema_version` — XML вибирає версію за registry і date.
- [ ] `test_receipt_accepted_updates_status` — Тільки прийнята квитанція ставить registered, date, registration number.
- [ ] `test_receipt_rejected_does_not_register` — Rejected receipt → не registered; посилання в журналі залишається.
- [ ] `test_network_retry_idempotent` — Двічі надісланий delivery job не дублює source invoice.
- [ ] `test_signed_payload_immutable` — Після відправлення XML і номер ПН не підмінюються.
- [ ] `test_no_private_key_storage` — VAT integration не читає/не зберігає private KEP key.

## Критерії готовності
- Усі тести зазначеного файлу `tests` фактично зелені; позначка `[x]` без результату запуску не є доказом.
- Кожне правило має позитивний і негативний тест; не змінювати назви полів, податкові схеми та права без погодженої зміни `docs/`.
- Перевірка в повному наборі `dev/test-all.sh` виконується рецензентом; незалежний review і зафіксований commit є обов'язковими.

## Поза межами
Загальне підписання та подання реалізує ZVT-021, не повторювати в VAT.
