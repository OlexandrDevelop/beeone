---
id: BUH-100
title: Операція (бухгалтерська) — поведінка полів шапки
kind: behavior
docs: бухоблік/операція-бухгалтерська.md
sections: Поведінка полів › Шапка
depends: BUH-008, BUH-005, FND-004, FND-005
needs: компанія/організації.md, компанія/нумерація.md, зарплата/співробітники.md, компанія/користувачі.md, компанія/валюти.md
files: beeone_app/ledger/doctype/ledger_operation/ledger_operation_form.py, beeone_app/ledger/doctype/ledger_operation/ledger_operation.js, beeone_app/ledger/translations/uk.csv
tests: beeone_app/tests/ledger/test_buh_100_ledger_operation_header_behavior.py
---

# Операція (бухгалтерська) — поведінка полів шапки

## Мета
Шапка нової операції заповнюється, а організація й дата поводяться як в описі.

## Що зробити
1. `on_create`: `posting_date`/`posting_time` — поточні; `organization` — основна організація користувача, інакше єдина в базі; `responsible` — співробітник поточного користувача; `owner` — поточний користувач.
2. `on_copy`: дата й час — поточні; `organization`, `operation_content`, `comment`, рядки — з оригіналу; номер порожній; `owner` — поточний користувач; `responsible` — співробітник поточного користувача.
3. `on_change("posting_date")`: якщо організація на нову дату не веде бухоблік — попередження «Організація «{о}» не веде бухоблік на {дата}».
4. `on_change("organization")`: рядки з субконто «Каси», «Банківські рахунки», «Договори» — попередження «Перевірте субконто: вони могли належати попередній організації» (значення не очищуються).
5. `@choice("Ledger Operation", "organization")`: без позначених на видалення, доступні користувачу, що ведуть бухоблік на дату документа.
6. `@choice("Ledger Operation", "responsible")`: співробітники організації, не звільнені.
7. `operation_content`: підказка — 20 останніх змістів операцій поточного користувача (`recent_contents()`); `document_amount` лише для читання; `comment` редагується в будь-якому стані; видимість `organization` — якщо організацій більше однієї; `owner` лише для читання.

## Тести
- [x] `test_defaults` — `on_date("2026-03-15")`: нова операція має `posting_date = 2026-03-15`, організацію користувача, `owner` = поточний користувач.
- [x] `test_single_org_default` — в базі одна організація — підставляється вона.
- [x] `test_copy_resets_date_number` — копія документа від 2026-01-10 → дата 2026-03-15, номер порожній, рядки збережені.
- [x] `test_date_change_warns_when_ledger_off` — організація не веде бухоблік на 2025-12-31: `change(doc, "posting_date", "2025-12-31")` → попередження «Організація «Ромашка» не веде бухоблік на 31.12.2025».
- [x] `test_org_change_warns_about_subconto` — рядок із субконто «Каси» → після зміни організації попередження «Перевірте субконто: вони могли належати попередній організації»; значення збережені.
- [x] `test_org_choice_only_with_ledger` — організація без запису `Ledger Policy` на дату не входить у вибір.
- [x] `test_responsible_choice_excludes_dismissed` — звільнений співробітник не вибирається.
- [x] `test_recent_contents_last_20` — після 25 операцій `recent_contents()` повертає 20 останніх, без повторів.
- [x] `test_organization_hidden_with_single_org` — метадані ховають `organization`, якщо організація одна.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Перевірки при проведенні — BUH-104.
