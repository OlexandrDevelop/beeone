---
id: ROZ-020
title: Фіскальний пристрій — поведінка полів: заповнення, копіювання, «При зміні» провайдера, організації, офлайну
kind: behavior
docs: роздріб/фіскальні-пристрої.md
sections: Поведінка полів › Шапка › Код, Найменування, Організація, Провайдер, Дозволити офлайн-режим, Максимальна тривалість офлайн, Ключ КЕП, Тестовий режим
depends: ROZ-002, FND-004
needs: звітність/регістр-параметри-податків.md, звітність/налаштування-подання.md, компанія/налаштування-користувачів.md
files: beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting_form.py, beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting.js, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_020_fd_behavior.py
---

# Фіскальний пристрій — поведінка полів: заповнення, копіювання, «При зміні» провайдера, організації, офлайну

## Мета
Форма «Фіскальний пристрій» заповнюється й реагує на зміну полів за описом: назва, організація, провайдер, офлайн; копіювання не переносить секрети.

## Що зробити
Обробники FND-004 у `fiscal_device_setting_form.py` (`beeone_app/tests/forms.py` для тестів):
1. `on_create`: `organization` — основна організація користувача (`User Default`); `allow_offline = 0`; `test_mode = 0`; `code` присвоюється при першому записі як 9-значний порядковий номер із ведучими нулями («000000001»).
2. `on_change("provider")`: `title` = «{назва провайдера} {fiscal_number}» (напр. «Checkbox 4000123456»), якщо `title` порожній або був автозаповнений; поля облікових даних показуються за провайдером (`depends_on`: `license_key` — checkbox/vchasno_kasa; `provider_login`, `provider_password` — checkbox; `kep_setting` — dps_prro). Якщо в полях іншого провайдера є значення — `confirm("Облікові дані іншого провайдера буде видалено")`; після підтвердження ці поля очищаються. Вибір `emulator` ставить `test_mode = 1`.
3. `on_change("fiscal_number")`: перераховує автозаповнений `title` як у п. 2.
4. `on_change("organization")`: очищає `kep_setting`; якщо провайдер `dps_prro` і в організації одне налаштування подання — підставляє його.
5. `on_change("allow_offline")`: при `1` — `offline_limit_hours` = значення параметра `prro_offline_limit_hours` (за замовчуванням 36); при `0` — поле очищається.
6. `on_change("kep_setting")`: нічого не змінює (чинність перевіряє ROZ-022).
7. `on_copy`: новий `code`; `title` = оригінал + « (копія)»; `fiscal_number`, `serial_number`, `license_key`, `provider_password`, `connection_state`, `last_check` очищуються; `provider` та інші поля копіюються.

## Тести
- [x] `test_code_assigned_on_first_save` — перший запис у порожній базі отримує `code == "000000001"`, наступний — `"000000002"`.
- [x] `test_default_organization` — `new("Fiscal Device Setting")` має `organization` з налаштувань користувача.
- [x] `test_title_filled_on_provider_and_number` — вибрано `checkbox`, `fiscal_number = "4000123456"` → `title == "Checkbox 4000123456"`.
- [x] `test_title_not_overwritten_when_edited` — якщо `title` задано вручну «Каса №1», зміна номера не міняє його.
- [x] `test_provider_change_asks_to_clear_foreign_secrets` — пристрій `checkbox` з `provider_login = "cashier1"`; зміна на `dps_prro` → запит «Облікові дані іншого провайдера буде видалено»; після підтвердження `provider_login` порожній.
- [x] `test_provider_change_without_foreign_values_no_prompt` — порожні облікові дані → запиту немає.
- [x] `test_emulator_sets_test_mode` — вибір `emulator` → `test_mode == 1`.
- [x] `test_organization_change_clears_kep` — зміна організації очищає `kep_setting`.
- [x] `test_single_kep_setting_autofilled` — `dps_prro`, в організації одне налаштування подання → `kep_setting` заповнено.
- [x] `test_allow_offline_fills_limit_from_tax_parameter` — параметр `prro_offline_limit_hours = 36`; `allow_offline = 1` → `offline_limit_hours == 36`; значення параметра 24 → 24.
- [x] `test_allow_offline_off_clears_limit` — `allow_offline = 0` → `offline_limit_hours` порожнє.
- [x] `test_copy_clears_secrets_and_number` — копія пристрою: `fiscal_number == ""`, `license_key` порожній, `title == "Checkbox 4000123456 (копія)"`, `provider == "checkbox"`, новий `code`.

## Поза межами
Перевірки при записі — ROZ-021, ROZ-022; шифрування — ROZ-023; кнопка «Перевірити з'єднання» — ROZ-024.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
