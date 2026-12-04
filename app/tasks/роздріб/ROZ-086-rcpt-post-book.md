---
id: ROZ-086
title: Чек — рухи: Книга обліку доходів і витрат (витрата на собівартість для ФОП на загальній системі)
kind: posting
docs: роздріб/чек.md
sections: Рухи по регістрах › Книга обліку доходів і витрат
depends: ROZ-083
needs: звітність/регістр-книга-обліку.md, компанія/облікова-політика.md, фінанси/статті-доходів-і-витрат.md
files: beeone_app/retail/doctype/pos_receipt/pos_receipt.py, beeone_app/retail/posting_book.py, beeone_app/retail/tax_adapter.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_086_pos_receipt_post_book.py
---

# Чек — рухи: Книга обліку доходів і витрат (витрата на собівартість для ФОП на загальній системі)

## Мета
ФОП на загальній системі відображає в книзі витрату на собівартість реалізованих запасів у даті продажу.

## Що зробити
Розширення `make_movements()`: **Tax Book Entry** (`Записи книги обліку`): `organization`, `entry_kind = expense`, `source_document` = чек, `counterparty` = роздрібний покупець, `item` (стаття) = `cost_of_goods`; `amount` = сума виду Видаток у регістрі «Stock» за цим чеком (початково за оцінкою; уточнюється закриттям місяця); `vat_amount = 0`; `entry_date` = дата чека. Умова: `tax_adapter.book_kind(organization, date) == "fop_general"` (адаптер `beeone_app/retail/tax_adapter.py`: `book_kind(organization, date) -> "fop_general"|"fop_single"|"llc_single3"|None` за обліковою політикою; у тестах підміняється) і сума > 0. Для інших організацій запису немає. Дохід цей документ у книгу не пише — його пише Звіт про роздрібні продажі (рішення про суперечність: у режимі «автоматизована точка» собівартість пише **чек**, звіт — лише дохід, щоб не було подвійного обліку).

## Тести
- [x] `test_expense_written_for_fop_general` — ФОП загальна, собівартість рядків 62.00 → один запис `expense`, стаття `cost_of_goods`, `amount 62.00`, `entry_date` = дата чека.
- [x] `test_no_entry_for_llc` — ТОВ на загальній → запису немає.
- [x] `test_no_entry_for_fop_single_tax` — ФОП ЄП → запису немає (чек витрат не пише).
- [x] `test_zero_cost_no_entry` — середня собівартість 0 → запису немає.
- [x] `test_entry_references_receipt` — `source_document` = чек.
- [x] `test_no_income_entry_from_receipt` — запис доходу відсутній.
- [x] `test_draft_writes_nothing`.

## Поза межами
Дохід у книгу — ROZ-159; сторно — ROZ-113.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
