---
id: BUH-027
title: План рахунків — ТЧ «Субконто»: номер, вид, лише обороти
kind: checks
docs: бухоблік/план-рахунків.md
sections: Табличні частини › Субконто; Поведінка полів › ТЧ «Субконто»
depends: BUH-002, BUH-001, BUH-025, FND-004, FND-005
files: beeone_app/ledger/doctype/ledger_account/ledger_account.py, beeone_app/ledger/doctype/ledger_account/ledger_account_form.py, beeone_app/ledger/doctype/ledger_account_subconto/ledger_account_subconto.py
tests: beeone_app/tests/ledger/test_buh_027_ledger_account_subconto_table.py
---

# План рахунків — ТЧ «Субконто»: номер, вид, лише обороти

## Мета
ТЧ «Субконто» рахунку підтримує до трьох видів субконто з перевірками й захистом від зміни при наявності проводок.

## Що зробити
1. Нумерація `idx` 1–3, перенумерація після видалення/переміщення рядків.
2. Колонка `subconto_kind`: при зміні `turnover_only = 0`; `@choice` — види, яких ще немає в ТЧ; при копіюванні рахунку — з оригіналу; з батька — з його ТЧ.
3. Перевірки: не більше трьох («Рахунок може мати не більше трьох субконто»); заповнений («Не заповнено вид субконто в рядку {n}»); без повторів («Вид субконто «{вид}» указано двічі»); для рахунку з проводками додавання, зміна, видалення і переміщення рядків та `turnover_only` заборонені («Рахунок {код} використовується в проводках; склад субконто змінити не можна»); у предвизначених ТЧ лише для читання.
4. `turnover_only`: нове значення вимагає перебудови підсумків (нагадування в повідомленні форми: функція `rebuild_needed(account)` ставить прапорець, який читає обробка «Перевірка регістрів»).

## Тести
- [x] `test_idx_renumbered_after_delete` — три рядки, видалено перший → `idx` 1, 2.
- [x] `test_max_three_rows` — четвертий рядок → «Рахунок може мати не більше трьох субконто».
- [x] `test_kind_required` — рядок без виду → «Не заповнено вид субконто в рядку 2».
- [x] `test_duplicate_kind` — двічі `counterparty` → «Вид субконто «Контрагенти» указано двічі».
- [x] `test_kind_change_resets_turnover_only` — `turnover_only = 1`, зміна виду → `turnover_only == 0`.
- [x] `test_kind_choice_excludes_used` — фільтр вибору в другому рядку не містить вид першого.
- [x] `test_copy_account_copies_rows` — копія 361 має ті самі три рядки.
- [x] `test_child_takes_parent_rows` — новий субрахунок 3611 із батьком 361: рядки субконто = батьківські.
- [x] `test_change_blocked_with_entries_add` — рахунок з проводками, додати рядок → «Рахунок 3611 використовується в проводках; склад субконто змінити не можна».
- [x] `test_change_blocked_with_entries_reorder` — поміняти порядок рядків місцями — те саме повідомлення.
- [x] `test_change_blocked_with_entries_turnover_only` — змінити `turnover_only` — те саме повідомлення.
- [x] `test_predefined_table_readonly` — додати рядок у 301 — відхилено.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Види субконто — BUH-001/021.
