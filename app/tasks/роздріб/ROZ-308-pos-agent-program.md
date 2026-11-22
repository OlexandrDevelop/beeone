---
id: ROZ-308
title: Програма каси — localhost-агент (Go): автопошук MG, Digest, драйвер «Хелп Мікро», COM-сканери, журнал, оновлення, інсталятори, емулятор MG
kind: integration
docs: роздріб/програма-каси.md
sections: Встановлення; Зв'язок зі сторінкою РМК; Автопошук апарата РРО (А2); Автентифікація; Команди програми; Сканери; Журнал і діагностика; Поведінка при помилці
depends: ROZ-306, ROZ-307
needs: 
files: agent/main.go, agent/mg/driver.go, agent/discovery/discovery.go, agent/server/server.go, agent/emulator/emulator.go, agent/build.sh
tests: hivefirm/tests/retail/test_roz_308_pos_agent_program.py
---

# Програма каси — localhost-агент (Go): автопошук MG, Digest, драйвер «Хелп Мікро», COM-сканери, журнал, оновлення, інсталятори, емулятор MG

## Мета
Програма каси для Windows і Linux (один статичний виконуваний файл Go) за описом; емулятор MG за протоколом «Хелп Мікро» для тестів; інсталятори публікуються в `hivefirm/public/agent/`.

## Що зробити
1. HTTP `127.0.0.1:17917…17927`, CORS лише для сайту, `Access-Control-Allow-Private-Network`; сполучення через `pairing_token`/`pair`; команди за таблицею «Команди програми»; WebSocket подій.
2. Автопошук А2 (остання адреса, `192.168.8.2` з додаванням адреси адаптеру RNDIS, SSDP, перевірка `/cgi/state`); вибір апарата за серійним номером.
3. Digest-автентифікація, порядок спроб за описом; таблиці `Tax`, `Pay`; операції з таблиці провайдера; перевірка дубля за останнім чеком.
4. COM-сканери; грошова скринька; локальний кільцевий журнал 10 МБ; відправка подій на сервер пакетами; `diagnostics`.
5. Автооновлення з сервера між чеками; інсталятори: Windows (`.exe`, автозапуск, драйвер RNDIS), Linux (`.deb`, `.AppImage`, systemd --user).
6. Емулятор MG: `/cgi/state`, `/cgi/chk`, `/cgi/tbl/Tax|Pay`, `/cgi/proc/printreport`, Digest, SSDP, режими помилок (папір, 24 год, pending).
7. Тест HiveFirm запускає емулятор і програму (бінарні файли збирає `agent/build.sh`) і проходить цикл через сервер.

## Тести
- [ ] `test_agent_binaries_built` — `build.sh` дає файли Windows і Linux.
- [ ] `test_discovery_finds_emulator` — емулятор на іншому порту/адресі знайдено, подія `agent.discover` з перевіреними адресами.
- [ ] `test_digest_default_then_prompt` — заводські значення не підійшли → запит пароля; правильний пароль збережено в пристрої.
- [ ] `test_register_device_via_agent` — програма реєструє пристрій каси.
- [ ] `test_full_shift_cycle_on_emulator` — зміна, продаж, повернення, внесення, X, Z через програму; номери чеків записано.
- [ ] `test_paper_error_and_pending` — помилка паперу до чека й `pending` після — тексти касиру й події.
- [ ] `test_no_duplicate_after_disconnect` — обрив після відправки → повтор не дублює чек.
- [ ] `test_cors_and_private_network` — чужий Origin → відмова; сайт → дозволено.
- [ ] `test_log_forwarding_offline_buffer` — сервер недоступний → події в локальному журналі, після відновлення — на сервері без втрат.
- [ ] `test_secrets_not_logged` — пароль, ключ, Authorization відсутні в журналі.

## Поза межами
Ручна перевірка на реальному апараті користувача — після злиття (звіт задачі).

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв (збирання бінарних файлів — один раз у фікстурі класу).
- Інсталятори в `hivefirm/public/agent/` відповідають версії сервера.
