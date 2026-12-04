---
id: ROZ-305
title: РМК — зміна, X/Z, внесення/видача, повернення, копія чека, скринька, діагностика, вихід; e2e РМК
kind: behavior
docs: роздріб/робоче-місце-касира.md
sections: Команди (кнопки); Кроки алгоритму (сценарій); Права
depends: ROZ-304, ROZ-007, ROZ-008
needs: роздріб/зміна.md#behavior
files: beeone_app/retail/page/pos_workplace/pos_workplace.js, beeone_app/retail/page/pos_workplace/pos_workplace.py, beeone_app/retail/page/pos_workplace/pos_commands.js, dev/e2e/scenarios/roz.spec.js, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_305_rmk_commands.py
---

# РМК — зміна, X/Z, внесення/видача, повернення, копія чека, скринька, діагностика, вихід; e2e РМК

## Мета
Решта команд РМК за таблицею «Команди» і e2e-сценарії повного циклу каси (у т. ч. режим касира), з подіями журналу.

## Що зробити
1. Відкрити зміну, X-звіт, закрити зміну (фактична готівка, розбіжність, Z), внесення/видача, повернення (пошук чека, вибір рядків), копія чека, відкрити скриньку, надіслати діагностику (показ номера сеансу), вийти.
2. PIN керівника для дій за описом (лише факт у журналі).
3. e2e `roz.spec.js`: вхід користувача з `pos_only` → лише РМК, спроба відкрити список → назад на РМК; відкрити зміну, скан двох товарів клавіатурним «сканером», оплата з рештою, повернення, внесення, X, закриття зміни; журнал містить усі події сеансу по порядку.

## Тести
- [x] `test_open_shift` — зміна відкрита, `shift.open`.
- [x] `test_x_report` — `shift.x_report`, зміна відкрита.
- [x] `test_close_shift_with_cash` — фактична готівка, розбіжність, `shift.close`.
- [x] `test_close_requires_right` — без `can_close_shift` → відмова.
- [x] `test_cash_in_out` — внесення й видача, `shift.cash_in`/`shift.cash_out`.
- [x] `test_refund_by_receipt` — повернення частини чека; без `can_refund` → відмова.
- [x] `test_receipt_copy` — копія останнього чека зміни.
- [x] `test_diagnostics_returns_session` — «Надіслати діагностику» → номер сеансу, подія `agent.diagnostics`.
- [x] `test_manager_pin_logged_without_pin` — знижка понад ліміт з PIN → подія без значення PIN.
- [x] `test_logout_event` — «Вийти» → `kiosk.logout`.

## Поза межами
Програма каси — ROZ-308.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв; e2e `roz.spec.js` зелений на PostgreSQL.
- Усі нові рядки мають переклади в `uk.csv` модуля.
