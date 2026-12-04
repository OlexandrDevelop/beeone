---
id: ROZ-022
title: Фіскальний пристрій — перевірки: облікові дані за провайдером, адреса API, офлайн-режим, КЕП, автозакриття
kind: checks
docs: роздріб/фіскальні-пристрої.md
sections: Поведінка полів › Шапка › Ключ ліцензії, Логін, Пароль, Ключ КЕП, Адреса API, Дозволити офлайн-режим, Автозакриття зміни о; Перевірки при записі
depends: ROZ-002, ROZ-021, FND-005
needs: звітність/налаштування-подання.md, звітність/регістр-параметри-податків.md
files: beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting.py, beeone_app/retail/fiscal/hosts.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_022_fd_checks_credentials.py
---

# Фіскальний пристрій — перевірки: облікові дані за провайдером, адреса API, офлайн-режим, КЕП, автозакриття

## Мета
Пристрій не зберігається без облікових даних свого провайдера, з чужою адресою API, з недійсним КЕП чи неправильним офлайн-лімітом.

## Що зробити
1. Облікові дані (`validate`): `checkbox` — `license_key`, `provider_login`, `provider_password` обов'язкові; `vchasno_kasa` — `license_key`; `dps_prro` — `kep_setting`; `emulator` — нічого. Повідомлення: «Вкажіть ключ ліцензії»; «Вкажіть логін касира провайдера»; «Вкажіть пароль касира провайдера»; «Вкажіть ключ КЕП».
2. `kep_setting` (для `dps_prro`): налаштування тієї ж організації; сертифікат чинний на сьогодні — інакше «Сертифікат КЕП недійсний (до {дата})», дата `ДД.ММ.РРРР`; ЄДРПОУ/РНОКПП сертифіката дорівнює коду організації — інакше «ЄДРПОУ/РНОКПП сертифіката не збігається з організацією». Дані сертифіката читає функція `cert_info(kep_setting) -> {valid_to: date, tax_id: str}` (у тестах підміняється).
3. `api_url` (необов'язкове): лише `https://` — «Адреса має починатися з https»; хост — у списку дозволених провайдера (`beeone_app/retail/fiscal/hosts.py`, `ALLOWED_HOSTS`: `checkbox` — `api.checkbox.in.ua`, `dev-api.checkbox.in.ua`; `vchasno_kasa` — `kasa.vchasno.ua`, `kasa-test.vchasno.ua`; `dps_prro` — `cabinet.tax.gov.ua`, `test-cabinet.tax.gov.ua`) — інакше «Адреса не належить провайдеру». Значення — припущення до звірки з документацією провайдерів; для `emulator` адреса не перевіряється.
4. Офлайн: при `allow_offline` — `offline_limit_hours` заповнений («Вкажіть максимальну тривалість офлайн-режиму»), 1 ≤ значення ≤ 168 («Тривалість офлайн-режиму має бути від 1 до 168 годин»), для `dps_prro` не більше параметра `prro_offline_limit_hours` («Для ПРРО ДПС офлайн-режим не довший за {n} год», {n} = 36 за замовчуванням).
5. `auto_close_time` порожнє — попередження (не помилка) «Автозакриття зміни не задано: зміна має бути закрита не рідше ніж раз на {n} год», {n} = параметр `shift_max_hours` (24).

## Тести
- [x] `test_checkbox_requires_license_key` — «Вкажіть ключ ліцензії».
- [x] `test_checkbox_requires_login` — «Вкажіть логін касира провайдера».
- [x] `test_checkbox_requires_password` — «Вкажіть пароль касира провайдера».
- [x] `test_vchasno_requires_only_license_key` — з `license_key` проходить без логіну й пароля.
- [x] `test_dps_requires_kep` — «Вкажіть ключ КЕП».
- [x] `test_emulator_needs_no_credentials`.
- [x] `test_kep_expired` — сертифікат діє до 2026-02-01, сьогодні 2026-03-15 → «Сертифікат КЕП недійсний (до 01.02.2026)».
- [x] `test_kep_tax_id_mismatch` — код сертифіката 12345678, організації 87654321 → «ЄДРПОУ/РНОКПП сертифіката не збігається з організацією».
- [x] `test_kep_other_org_rejected` — налаштування чужої організації відхиляється через `@choice`.
- [x] `test_api_url_must_be_https` — `http://api.checkbox.in.ua` → «Адреса має починатися з https».
- [x] `test_api_url_foreign_host_rejected` — `https://evil.example.com` для `checkbox` → «Адреса не належить провайдеру»; `https://dev-api.checkbox.in.ua/api/v1` проходить.
- [x] `test_offline_limit_required` — `allow_offline = 1`, ліміт порожній → «Вкажіть максимальну тривалість офлайн-режиму».
- [x] `test_offline_limit_range` — 0 і 169 → «Тривалість офлайн-режиму має бути від 1 до 168 годин»; 168 для `checkbox` проходить.
- [x] `test_dps_offline_limit_not_above_parameter` — `dps_prro`, параметр 36, ліміт 48 → «Для ПРРО ДПС офлайн-режим не довший за 36 год»; 36 проходить.
- [x] `test_auto_close_warning_when_empty` — порожнє `auto_close_time` → повідомлення-попередження з «24 год»; запис збережено.
- [x] `test_auto_close_no_warning_when_set` — `auto_close_time = "23:30:00"` → попередження немає.

## Поза межами
Унікальність, організація, емулятор — ROZ-021; шифрування — ROZ-023.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
