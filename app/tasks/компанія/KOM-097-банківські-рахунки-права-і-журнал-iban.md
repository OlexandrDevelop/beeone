---
id: KOM-097
title: Банківські рахунки — права на створення за типом власника, обмеження зміни IBAN, журнал змін
kind: checks
docs: компанія/банківські-рахунки.md
sections: Права; Поведінка полів › Шапка › Ліміт платежу (хто змінює)
depends: KOM-008, KOM-091, KOM-093
needs: контрагенти/контрагенти.md
files: beeone_app/company/doctype/bank_account/bank_account.py, beeone_app/company/platform.py, beeone_app/company/translations/uk.csv
tests: beeone_app/tests/company/test_kom_097_bank_account_rights.py
---

# Банківські рахунки — права і журнал IBAN

## Мета
Менеджер з продажу і закупівельник створюють рахунки лише контрагентам і не можуть змінити IBAN існуючого рахунку (захист від підміни реквізитів); IBAN змінюють лише бухгалтер-обліковець, керівник, адміністратор, і зміна лишається в журналі.

## Що зробити
1. `bank_account.py`: `has_permission(doc, ptype, user)` та `validate`:
   - створення рахунку з `owner_type = organization` — лише «Бухгалтер-обліковець», «Керівник», «Адміністратор»; «Менеджер з продажу» і «Закупівельник» отримують `PermissionError` (Рішення: опис дозволяє їм лише рахунки контрагентів);
   - створення рахунку з `owner_type = counterparty` — «Менеджер з продажу», «Закупівельник», «Бухгалтер-обліковець», «Керівник», «Адміністратор»; для двох перших — тільки з доступом до цього контрагента (стандартні User Permission);
   - зміна `iban` збереженого рахунку — лише «Бухгалтер-обліковець», «Керівник», «Адміністратор»; інакше «Недостатньо прав для зміни номера рахунку (IBAN)» (Рішення: текст опис не наводить);
   - `payment_limit` змінюють лише «Бухгалтер-обліковець», «Керівник», «Адміністратор» (Рішення: «Бухгалтер, Керівник, Адміністратор» з опису поля) — інакше «Недостатньо прав для зміни ліміту платежу».
2. Журнал змін: `Bank Account` у `CHANGE_LOG` (додано в KOM-008); зміна `iban` лишає `Version` з автором і старим значенням; метод `Bank Account.iban_history()` повертає `{date, user, old, new}`.
3. Інші поля збереженого рахунку контрагента «Менеджер з продажу» і «Закупівельник» змінювати можуть (запис дозволено), окрім `iban` і `payment_limit` (Рішення: опис обмежує лише IBAN і ліміт).
4. Читання — усі ролі (звірка зі структурою KOM-008); позначка на видалення — «Адміністратор».
5. Переклади.

## Тести
- [x] `test_sales_manager_creates_counterparty_account` — «Менеджер з продажу» створює рахунок контрагента.
- [x] `test_purchaser_creates_counterparty_account` — «Закупівельник» створює рахунок контрагента.
- [x] `test_sales_manager_cannot_create_organization_account` — `PermissionError`.
- [x] `test_purchaser_cannot_create_organization_account` — `PermissionError`.
- [x] `test_accountant_creates_both_types` — «Бухгалтер-обліковець» створює обидва типи.
- [x] `test_manager_and_admin_create_both_types` — «Керівник» і «Адміністратор» теж.
- [x] `test_cashier_cannot_create` — «Касир» → `PermissionError`.
- [x] `test_sales_manager_cannot_change_iban` — зміна IBAN існуючого рахунку → «Недостатньо прав для зміни номера рахунку (IBAN)».
- [x] `test_purchaser_cannot_change_iban`.
- [x] `test_accountant_can_change_iban` — і «Керівник», і «Адміністратор».
- [x] `test_sales_manager_can_change_comment` — зміна `comment` рахунку контрагента проходить.
- [x] `test_sales_manager_cannot_change_payment_limit` — «Недостатньо прав для зміни ліміту платежу».
- [x] `test_accountant_can_change_payment_limit`.
- [x] `test_iban_change_logged` — зміна IBAN бухгалтером → `iban_history()[0] == {old: <старий>, new: <новий>, user: <бухгалтер>, date: 2026-03-15}`.
- [x] `test_iban_history_ignores_other_fields`.
- [x] `test_everyone_reads` — усі 7 ролей читають рахунок організації.
- [x] `test_sales_manager_scoped_by_counterparty_permission` — з User Permission на контрагента А менеджер не створює рахунок контрагенту Б.
- [x] `test_uk_messages` — переклади повідомлень.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.

## Поза межами
- Структура прав DocType — KOM-008; групи доступу контрагентів — підсистема контрагентів/адміністрування.
