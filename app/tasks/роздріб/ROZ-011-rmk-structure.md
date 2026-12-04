---
id: ROZ-011
title: Робоче місце касира — каркас: сторінка POS Workplace, доступ, функціональна опція use_retail
kind: structure
docs: роздріб/робоче-місце-касира.md
sections: Призначення; Параметри (поля сторінки); Права
depends: ROZ-001, ROZ-003, ROZ-004, ROZ-006, FND-003, FND-007, FND-008, FND-010
needs: компанія/константи.md, компанія/налаштування-користувачів.md, компанія/користувачі.md
files: beeone_app/retail/page/pos_workplace/pos_workplace.json, beeone_app/retail/page/pos_workplace/pos_workplace.py, beeone_app/retail/page/pos_workplace/pos_workplace.js, beeone_app/retail/platform.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_011_rmk_structure.py
---

# Робоче місце касира — каркас: сторінка POS Workplace, доступ, функціональна опція use_retail

## Мета
Існує сторінка `pos-workplace` («Робоче місце касира») з доступом лише за роллю й опцією `use_retail`, та серверна точка входу, що віддає початковий стан (каса, зміна); решта функцій — окремі задачі.

## Що зробити
1. Сторінка `pos-workplace`, роль «Касир» (лише свої каси) і «Керівник». Запис у `DESK`.
2. Серверний метод `beeone_app.retail.page.pos_workplace.pos_workplace.get_state(pos_register=None)` → `{pos_register, shift, shift_state, online, pending_offline_count, shift_age_hours}`; `pos_register` за замовчуванням — остання каса користувача зі збережених налаштувань користувача (`User Default`, ключ `pos_register`), якщо вибір один — він.
3. Доступ до `get_state` лише при ввімкненій функціональній опції `use_retail` (`BeeOne Settings`), інакше помилка «Роздрібна торгівля вимкнена».
4. Якщо користувач не касир жодної каси — помилка «Користувач не є касиром жодної каси».

## Тести
- [x] `test_page_registered_roles` — сторінка існує; ролі «Касир», «Керівник»; «Бухгалтер» доступу не має.
- [x] `test_state_single_register` — користувач — касир однієї каси → `get_state()["pos_register"]` = ця каса, `shift` порожня, `shift_state` порожній.
- [x] `test_state_last_register_from_user_defaults` — касир двох кас, у налаштуваннях користувача остання — друга → повертається друга.
- [x] `test_state_with_open_shift` — є відкрита зміна → `shift` = її ім'я, `shift_state == "open"`, `shift_age_hours` обчислено з `posting_date`+`posting_time` (зміна 2 год тому → 2.0).
- [x] `test_pending_offline_count` — два чеки `offline_pending` у зміні → `pending_offline_count == 2`.
- [x] `test_option_off_blocks` — `use_retail = 0` → «Роздрібна торгівля вимкнена».
- [x] `test_not_a_cashier` — користувач із роллю «Касир», якого немає в ТЧ жодної каси → «Користувач не є касиром жодної каси».
- [x] `test_desk_registered` — сторінка в розділі «Роздріб».

## Поза межами
Поле сканування, кошик, оплата, команди, індикатор — ROZ-300…ROZ-307.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
