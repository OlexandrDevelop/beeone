---
id: ROZ-302
title: Режим касира — налаштування pos_only, вхід лише в РМК на весь екран, серверна заборона, автоналаштування каси РРО
kind: behavior
docs: компанія/налаштування-користувачів.md, роздріб/робоче-місце-касира.md
sections: Робоче місце касира (`pos_only`); Режим касира; Права
depends: ROZ-011, ROZ-300, KOM-016
needs: роздріб/каси-рро.md, компанія/структурні-одиниці.md
files: beeone_app/company/doctype/user_default/user_default.json, beeone_app/retail/kiosk.py, beeone_app/public/js/beeone_kiosk.js, beeone_app/hooks.py, beeone_app/retail/platform.py, beeone_app/company/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_302_cashier_mode.py
---

# Режим касира — налаштування pos_only, вхід лише в РМК на весь екран, серверна заборона, автоналаштування каси РРО

## Мета
Галочка «Робоче місце касира» в налаштуваннях користувача вмикає режим касира: після входу лише РМК на весь екран без оболонки, сервер відхиляє все інше, каса РРО налаштовується автоматично; усе пишеться в журнал дій каси.

## Що зробити
1. Поле `pos_only` (Булево) у `User Default` з перевірками й видимістю за описом; зміна — лише «Адміністратор»/«Керівник»; «так» завершує поточні сеанси користувача.
2. Сервер (`before_request`): для користувача з `pos_only` дозволені лише методи РМК (`beeone_app.retail.page.pos_workplace.*`), журналу (`beeone_app.retail.pos_log.write`), програми каси (`beeone_app.retail.agent.*`), вихід, ресурси сторінки й методи платформи, без яких сторінка не працює (перелік — у `kiosk.py`); решта — 403 «Доступно лише робоче місце касира» і подія `kiosk.blocked` (метод/адреса).
3. Boot: прапорець `pos_only`; `beeone_kiosk.js` відкриває `pos-workplace` на весь екран, приховує оболонку BeeOne (меню, робочий стіл, панель вікон, пошук), перехоплює зміну маршруту назад на РМК, подія `kiosk.enter`.
4. Автоналаштування при першому вході (`kiosk.autosetup`): каса РРО «Каса <ім'я>» з організацією/складом/видом цін за описом, користувач — касир з `can_close_shift`; повторний вхід нічого не створює.
5. Вихід — лише команда «Вийти» РМК (`kiosk.logout`).

## Тести
- [x] `test_field_and_visibility` — поле `pos_only`, видиме при `use_retail`.
- [x] `test_requires_use_retail` — `use_retail` вимкнено → «Роздріб вимкнено в налаштуваннях обліку».
- [x] `test_only_admin_or_head_changes` — «Касир» сам змінити не може → «Недостатньо прав для зміни режиму касира».
- [x] `test_requires_organization` — немає основної організації й кілька організацій → «Вкажіть основну організацію користувача».
- [x] `test_sessions_closed_on_enable` — увімкнення завершує сеанси користувача.
- [x] `test_guard_blocks_other_methods` — `frappe.client.get_list` для pos_only → 403 і подія `kiosk.blocked`.
- [x] `test_guard_allows_pos_methods` — методи РМК, журналу, програми каси доступні.
- [x] `test_guard_ignores_regular_users` — користувач без `pos_only` не обмежений.
- [x] `test_boot_flag` — boot містить `pos_only`.
- [x] `test_autosetup_creates_register` — касир без каси → створено касу з організацією/складом/видом цін, касир з правом закривати зміну, подія `kiosk.autosetup`.
- [x] `test_autosetup_idempotent` — повторний вхід нічого не створює.
- [x] `test_autosetup_existing_cashier` — касир наявної каси → нічого не створюється.

## Поза межами
Вигляд РМК — ROZ-303…305.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв; e2e-сценарій входу касира — у ROZ-305.
- Усі нові рядки мають переклади в `uk.csv` модуля.
