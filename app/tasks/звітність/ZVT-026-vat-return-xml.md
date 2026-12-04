---
id: ZVT-026
title: Декларація ПДВ — Д1/Д5, пакети XML і валідація XSD
kind: integration
docs: звітність/декларація-пдв.md
sections: Додатки; XML; Строки
depends: ZVT-010, ZVT-024, ZVT-025, ZVT-022, ZVT-028
files: beeone_app/tax_reporting/report/vat_return/vat_return.py, beeone_app/tax_reporting/integrations/vat_package.py
tests: beeone_app/tests/tax_reporting/test_zvt_026_vat_xml.py
---

# Декларація ПДВ — Д1/Д5, пакети XML і валідація XSD

## Мета
Реалізувати один визначений сценарій за «Додатки; XML; Строки» у `docs/звітність/декларація-пдв.md` без змін нормативних ідентифікаторів, інших модулів та невизначених технічних рішень.

## Що зробити
1. Д1: розшифрувати VAT liabilities/credit за контрагентом, ІПН/ознака неплатника, номером ПН; Д5 — коригування; включати лише за умовою docs.
2. XML пакета (main + addenda) формується згідно з versioned schema/XSD registry, а не hard-coded year/form id; інших додатків немає як auto-generated без окремого рішення.
3. Blocking VAT-1/2/3/4/7 зупиняють XML для подання. Підпис/подання/квитанції — ZVT-029, не дублювати pipeline.
4. Будь-яка невідома/застаріла або непідтверджена схема ДПС → fail-closed; випуск лише після регуляторної перевірки XSD.

## Тести
- [x] `test_d1_lines_by_counterparty` — D1 містить суми/контрагента/ПН і не губить рядків.
- [x] `test_d5_if_adjustments` — D5 лише при реальних коригуваннях.
- [x] `test_missing_tin_blocks_xml` — Без ІПН/ознаки неплатника не створюється submission XML.
- [x] `test_unsupported_schema_blocks` — Немає підтвердженої версії XSD => BLOCKED.
- [x] `test_xml_package_versioned` — Коректний main+attachments та declared registry version.
- [x] `test_no_signing_in_report_module` — Пакетний XML не запускає KEP напряму.

## Критерії готовності
- Усі тести зазначеного файлу `tests` фактично зелені; позначка `[x]` без результату запуску не є доказом.
- Кожне правило має позитивний і негативний тест; не змінювати назви полів, податкові схеми та права без погодженої зміни `docs/`.
- Перевірка в повному наборі `dev/test-all.sh` виконується рецензентом; незалежний review і зафіксований commit є обов'язковими.

## Поза межами
Загальні КЕП/квитанції/HTTP — ZVT-029; тут лише побудова valid XML пакета.
