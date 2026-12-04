---
id: ROZ-306
title: Програма каси — серверна частина: POS Agent, сполучення, реєстрація пристрою, роздача інсталяторів
kind: structure
docs: роздріб/програма-каси.md
sections: Встановлення; Зв'язок зі сторінкою РМК; Автореєстрація пристрою; Запис програми каси на сервері; Права
depends: ROZ-002, ROZ-003, ROZ-300
needs: компанія/користувачі.md
files: beeone_app/retail/doctype/pos_agent/pos_agent.json, beeone_app/retail/doctype/pos_agent/pos_agent.py, beeone_app/retail/agent.py, beeone_app/retail/platform.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_306_pos_agent.py
---

# Програма каси — серверна частина: POS Agent, сполучення, реєстрація пристрою, роздача інсталяторів

## Мета
Сервер знає встановлені програми каси й безпечно з ними сполучається; програма реєструє фіскальний пристрій своєї каси й пише журнал; сервер віддає інсталятори.

## Узгодження контракту

Рішення Team Lead для T-2602 від 28.11.2026: схемні передумови ROZ-307 п.1 перенесено сюди, щоб усунути циклічну залежність. Це значення `mg_helpmicro`, поля MG у `Fiscal Device Setting`, перевірка оператора 1…99, шифрування пароля та адитивна ідемпотентна міграція зі збереженням даних. Сам провайдер `FiscalDevice` лишається в ROZ-307.

Контракт API: `pairing_token` повертає рядок; `pair` — `{agent_id, key}`. Заголовки агента: `X-HiveFirm-Agent-ID`, `X-HiveFirm-Agent-Key`; метод журналу — `beeone_app.retail.pos_log.write` (також псевдонім `beeone_app.retail.agent.write`), без входу від імені касира. `register_device.info`: `model`, `serial`, `fiscal_number` (необов’язково), `address`, `operator` (типово 1), `password` (необов’язково). `get_state.agent_version` — версія сервера. `installer.os`: `windows`, `linux` (deb), `linux-appimage`; файли `HiveFirm-Kasa-{version}.exe/.deb/.AppImage` створює ROZ-308, відсутній файл — 404.

## Що зробити
1. DocType `POS Agent` за описом (ключ — лише хеш), права: «Адміністратор» читає й відкликає; касир — немає доступу.
2. `pairing_token(pos_register)` — одноразовий, 5 хв, касир каси; `pair(token, agent_id, version, os, host)` → ключ програми (один раз), запис `POS Agent`, подія `agent.pair`.
3. Автентифікація програми: заголовок з `agent_id` і ключем; відкликана або невідома → 401, подія.
4. `register_device(info)` — створює/оновлює фіскальний пристрій «Апаратний РРО MG» каси програми й записує в касу (за описом «Автореєстрація пристрою»); `update_device(address)`; `heartbeat(version)`.
5. `installer(os)` — віддає файл інсталятора версії сервера з `beeone_app/public/agent/`; версія сервера — у `get_state` РМК.

## Тести
- [x] `test_structure_and_rights` — поля, хеш замість ключа, права.
- [x] `test_pairing_token_single_use_and_expiry` — повторне використання і 6 хв → відмова.
- [x] `test_pair_creates_agent_and_key` — ключ повертається один раз; у базі лише хеш.
- [x] `test_agent_auth_revoked` — відкликана програма → 401 і подія.
- [x] `test_register_device_creates_fiscal_device` — пристрій MG з `serial`, фіскальним номером, адресою; каса посилається на нього.
- [x] `test_register_device_existing_same_serial` — повтор — оновлення, не дубль.
- [x] `test_agent_writes_log_for_own_register` — програма пише в журнал лише своєї каси.
- [x] `test_installer_by_os` — Windows/Linux файли; невідома ОС → відмова.

## Поза межами
Сама програма — ROZ-308; провайдер MG — ROZ-307.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
