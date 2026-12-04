---
id: BUH-130
title: Журнал проводок — вибірка проводок і колонки
kind: report
docs: бухоблік/звіт-журнал-проводок.md
sections: Колонки (показники); Групування; Параметри (відбори)
depends: BUH-010
needs: компанія/організації.md
files: beeone_app/ledger/report/ledger_journal/ledger_journal.py
tests: beeone_app/tests/ledger/test_buh_130_journal_columns.py
---

# Журнал проводок — вибірка проводок і колонки

## Мета
Журнал повертає проводки за період з відборами, колонками й сортуванням з опису.

## Що зробити
1. Колонки: `posting_date` (дд.мм.рррр), `registrar` (подання реєстратора, посилання), `line_no`, `account_dr`, `subconto_dr` (значення 1–3 через «; »), `account_cr`, `subconto_cr`, `amount` (підсумок «сума», 15,2), `qty_dr`, `qty_cr` (15,3), `currency_dr`, `currency_amount_dr`, `currency_cr`, `currency_amount_cr`, `content`, `rule_code`, `organization` (показується, якщо в відборі більше однієї організації).
2. Відбори: період; організації; `account_dr`/`account_cr` (з субрахунками); `registrar` (період ігнорується); `registrar_type`; `rule_code`; `manual_only` (`is_manual = 1`); `subconto_value` (значення є в субконто Дт або Кт). Сортування: дата, документ, номер рядка. Читання — `queries.entries` (BUH-052); ліміт: перевищення → повідомлення «Показано перші {n} проводок; звузьте період або відбори».

## Тести
- [x] `test_period_filter` — проводки 2026-03-05 і 2026-04-02; період березня → одна.
- [x] `test_sort_order` — проводки двох документів одного дня — за документом, у межах — за `line_no`.
- [x] `test_filter_account_dr_with_subaccounts` — відбір Дт `36` повертає проводки Дт 361 і 362.
- [x] `test_filter_account_cr` — відбір Кт `702`.
- [x] `test_registrar_ignores_period` — `registrar` = документ від 2025-12-10 при періоді березня 2026 → всі проводки документа.
- [x] `test_registrar_type_filter` — `registrar_type = Ledger Operation` залишає лише проводки операцій.
- [x] `test_rule_code_filter` — `rule_code = "К1"` → лише проводки кроку К1.
- [x] `test_manual_only` — `manual_only` показує лише `is_manual = 1`.
- [x] `test_subconto_value_any_side` — контрагент К у субконто Кт 631 і Дт 361 → обидві проводки знайдено.
- [x] `test_subconto_columns_joined` — субконто «Ромашка; Договір 5; Рахунок-фактура 7» через «; ».
- [x] `test_org_column_only_if_multiple` — при одній організації колонки `organization` немає; при двох — є.
- [x] `test_limit_truncation_message` — `limit = 2` і 3 проводки → 2 рядки та повідомлення «Показано перші 2 проводок; звузьте період або відбори».
- [x] `test_amount_total_row` — рядок підсумку суми дорівнює сумі рядків.
- [x] `test_columns_order` — порядок колонок за описом.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Варіанти, розшифровка, оформлення — BUH-131.
