---
id: ROZ-005
title: Регістр «Гроші в касах РРО» — структура: Accumulation Balance POS Cash Register, контроль від'ємного залишку
kind: structure
docs: роздріб/регістр-гроші-в-касах-рро.md
sections: Призначення; Структура; Контроль; Підсумки та продуктивність
depends: ROZ-001, ROZ-004, FND-003, FND-006, FND-007, FND-008
needs: компанія/організації.md, компанія/валюти.md
files: beeone_app/retail/doctype/pos_cash_register/pos_cash_register.json, beeone_app/retail/doctype/pos_cash_register/pos_cash_register.py, beeone_app/retail/balances.py, beeone_app/retail/translations/uk.csv, beeone_app/tests/factories/retail.py
tests: beeone_app/tests/retail/test_roz_005_pos_cash_register_structure.py
---

# Регістр «Гроші в касах РРО» — структура: Accumulation Balance POS Cash Register, контроль від'ємного залишку

## Мета
Існує регістр накопичення «Гроші в касах РРО» з вимірами, ресурсом і контролем від'ємного залишку каси; документи пишуть у нього лише через `make_movements()`.

## Що зробити
1. Регістр `POS Cash Register` (`Register`, вид `Accumulation: Balance`): виміри `organization` (Link `Organization`, RLS так), `pos_register` (Link `POS Register`), `currency` (Link `Currency`), `shift` (Link `POS Shift`); ресурс `amount` Currency(15,2); реквізит `movement_kind` Select `sale`/`return`/`service_in`/`service_out` (назви «Продаж», «Повернення», «Внесення», «Видача»).
2. Підсумки: «Monthly turnovers + current balance»; індекси (`organization`, `pos_register`) та (`shift`).
3. `beeone_app/retail/balances.py`: `check_pos_cash(doc, rows)` — викликає `core.balances.check_negative("POS Cash Register", dimensions=["organization","pos_register","currency"], resource="amount", message=_("У касі РРО недостатньо готівки: залишок {0}"))`; залишок читається **без** виміру `shift` (залишок наскрізний між змінами, рішення опису).
4. Перевищення неможливе навіть для користувача з правом проведення з від'ємним залишком; виняток — користувач з роллю «Адміністратор»: функція `allow` повертає істину лише для нього і при цьому пише запис у журнал реєстрації (`Activity Log`) з текстом «Проведення з від'ємним залишком каси РРО {каса}».
5. Фабрика `make_pos_cash_balance(pos_register, amount)` — створює допоміжний документ-реєстратор, що додає `amount` у регістр (для тестів інших задач).
6. Переклади.

## Тести
- [x] `test_register_kind_and_roles_of_fields` — вид `Accumulation: Balance`; `organization`, `pos_register`, `currency`, `shift` — виміри; `amount` — ресурс; `movement_kind` — реквізит.
- [x] `test_movement_kind_options` — `sale`, `return`, `service_in`, `service_out`.
- [x] `test_totals_mode` — підсумки «Monthly turnovers + current balance».
- [x] `test_balance_ignores_shift_dimension` — прихід 100,00 у зміні A і видаток 40,00 у зміні B за однією касою → залишок каси 60,00.
- [x] `test_negative_balance_rejected` — видаток 50,01 при залишку 50,00 → «У касі РРО недостатньо готівки: залишок 50.00», рухів немає.
- [x] `test_exact_balance_allowed` — видаток 50,00 при залишку 50,00 проходить.
- [x] `test_other_register_not_affected` — від'ємний залишок іншої каси не блокує проведення.
- [x] `test_user_with_negative_right_still_blocked` — користувач з правом «проводити з від'ємним залишком» (роль «Керівник») не обходить контроль.
- [x] `test_administrator_override_logged` — «Адміністратор» проводить видаток понад залишок; створено `Activity Log` з текстом «Проведення з від'ємним залишком каси РРО {код каси}».
- [x] `test_factory_balance_helper` — `make_pos_cash_balance(cash, 70)` дає залишок 70,00.

## Поза межами
Самі рухи пишуть задачі `posting` Чека, Повернення, Службового внесення/видачі.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
