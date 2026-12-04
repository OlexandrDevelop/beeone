---
id: ROZ-023
title: Фіскальний пристрій — секрети: шифрування, маска, заборона повернення в API і журнали
kind: integration
docs: роздріб/фіскальні-пристрої.md
sections: Призначення; Поведінка полів › Ключ ліцензії, Пароль / PIN касира; Відкриті питання
depends: ROZ-002, ROZ-020
files: beeone_app/retail/fiscal/secrets.py, beeone_app/retail/doctype/fiscal_device_setting/fiscal_device_setting.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_023_fd_secrets.py
---

# Фіскальний пристрій — секрети: шифрування, маска, заборона повернення в API і журнали

## Мета
Ключ ліцензії та пароль касира провайдера зберігаються зашифрованими, не повертаються в жодному виклику API і не потрапляють у журнали та повідомлення.

## Що зробити
1. Поля `license_key`, `provider_password` — тип `Password` платформи (шифрування при збереженні). Після збереження форма показує лише маску «••••».
2. `beeone_app/retail/fiscal/secrets.py`: `get_secret(name, fieldname) -> str` (лише серверний код, через `get_decrypted_password`; без права запису — `PermissionError` для виклику з HTTP-запиту, `frappe.local.request` заданий); `strip_secrets(text, name) -> str` — замінює у тексті всі наявні секрети (ключ, пароль, логін) на `***`; `public_dict(doc)` — словник документа без секретних полів.
3. Нове введення замінює значення; порожнє введення (поле не змінене) залишає без змін.
4. Копіювання не переносить секрети (ROZ-020).
5. Усі повідомлення провайдера (`provider_message`, виключення `FiscalError`) проходять `strip_secrets` у задачах інтеграції.

## Тести
- [x] `test_password_stored_encrypted` — після `save()` значення в таблиці `__Auth` не дорівнює відкритому тексту; `get_secret(name, "license_key") == "LK-SECRET-1"`.
- [x] `test_form_shows_mask_only` — `doc.get_password` недоступний з `as_dict()`: у `as_dict()` значення — маска `*****`.
- [x] `test_api_get_does_not_return_secret` — `frappe.client.get` для «Керівник» не містить `LK-SECRET-1`.
- [x] `test_empty_input_keeps_value` — повторний `save()` з порожнім `license_key` лишає старий ключ.
- [x] `test_new_value_replaces` — введення `LK-SECRET-2` замінює; `get_secret` повертає `LK-SECRET-2`.
- [x] `test_get_secret_blocked_for_http_request` — `get_secret` з `frappe.local.request` → `PermissionError`.
- [x] `test_strip_secrets_masks_all` — текст «auth failed LK-SECRET-1 pass hunter2 login cashier1» → «auth failed *** pass *** login ***».
- [x] `test_public_dict_has_no_secret_fields` — немає ключів `license_key`, `provider_password`.
- [x] `test_secrets_not_in_provider_log` — виклик емулятора з `api_key="LK-SECRET-1"` не залишає секрету в логері `beeone_providers`.

## Поза межами
Реалізації провайдерів — ROZ-031…ROZ-036.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
