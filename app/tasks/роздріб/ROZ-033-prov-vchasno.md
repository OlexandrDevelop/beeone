---
id: ROZ-033
title: Провайдер Вчасно.Каса — реалізація FiscalDevice на заглушці HTTP
kind: integration
docs: роздріб/фіскальні-пристрої.md, роздріб/перерахування.md
sections: Фіскальні пристрої › Призначення, Ключ ліцензії / токен, Адреса API; Перерахування › Провайдер фіскалізації (Вчасно.Каса)
depends: ROZ-030
files: beeone_app/retail/fiscal/vchasno.py
tests: beeone_app/tests/retail/test_roz_033_prov_vchasno.py
---

# Провайдер Вчасно.Каса — реалізація FiscalDevice на заглушці HTTP

## Мета
Клас `VchasnoDevice(BaseFiscalDevice)` виконує контракт `FiscalDevice` для «Вчасно.Каса» (автентифікація токеном каси).

## Що зробити
Формат обміну прийнято в цій задачі (звірити з документацією сервісу). Базова адреса: `api_url`, інакше `https://kasa.vchasno.ua/api/v3`; єдина точка: `POST {base}/fiscal/execute`, заголовок `Authorization: <license_key>` (токен), тіло `{"fiscal": {"task": <ціле>, "receipt": {...}}}`; відповідь `{"errortxt": null|"текст", "info": {...}}`. Коди завдань: `OPEN_SHIFT=0`, `SELL=1`, `RETURN=2`, `SERVICE_IN=3`, `SERVICE_OUT=4`, `X_REPORT=10`, `CLOSE_SHIFT=11`, `PING=100`.
1. Помилка бізнес-рівня: `errortxt` непорожній → `FiscalError(errortxt)` (HTTP 200 теж); HTTP 401 → `FiscalError("Невірний токен каси")`.
2. `open_shift`: `task 0` → `info {"shift_id", "opened_at"}`.
3. `sell`: `task 1`, `receipt = {"id", "rows": [{"code", "name", "cnt": quantity, "price": копійки, "taxgrp": "А"|"Б"|"В"|"Г"}], "pays": [{"type": 0|1, "sum": копійки}], "sum": total}` (`type` 0 — готівка, 1 — картка); відповідь `info {"fiscal_code", "fiscal_datetime", "qr"}`; обрив — `FiscalOffline`.
4. `refund`: `task 2`, тіло як у `sell` плюс `"related_id"`.
5. `service_in`/`service_out`: `task 3`/`4`, `receipt {"sum": amount}` → `info {"fiscal_code"}`.
6. `x_report`/`close_shift`: `task 10`/`11` → `info` містить усі ключі `Z_KEYS` (суми в копійках) і для закриття — `"z_report_no"`.
7. `ping`: `task 100` → `info {"fiscal_number", "serial_number"}`.
8. Секрети не потрапляють в `FiscalError` (через `strip_secrets` основи). Реєстрація в `registry.PROVIDERS["vchasno_kasa"]`.

## Тести
- [x] `test_authorization_header_is_token` — `Authorization == "TOKEN-VK-1"`.
- [x] `test_open_shift_payload_and_result` — `task == 0`; відповідь `{"shift_id": "VK-S1", "opened_at": "2026-03-15T09:00:00"}` передається далі.
- [x] `test_sell_payload_rows_and_pays` — товар `{code: "A1", name: "Хліб", quantity: 2000, price: 1250, vat_group: "А"}`, оплата `{cash: 1000, card: 1500}` → `rows[0] == {"code": "A1", "name": "Хліб", "cnt": 2000, "price": 1250, "taxgrp": "А"}`, `pays == [{"type": 0, "sum": 1000}, {"type": 1, "sum": 1500}]`, `sum == 2500`.
- [x] `test_sell_result_mapping` — `info {"fiscal_code": "VK-77", "fiscal_datetime": "2026-03-15T10:00:01", "qr": "https://vchasno.ua/q/77"}` → ті самі ключі.
- [x] `test_sell_offline_on_connection_loss` — `FiscalOffline`.
- [x] `test_business_error_in_http_200` — `{"errortxt": "Зміну не відкрито", "info": null}` → `FiscalError("Зміну не відкрито")`.
- [x] `test_http_401_message` — «Невірний токен каси».
- [x] `test_refund_task_and_related_id` — `task == 2`, `receipt["related_id"]` присутній.
- [x] `test_service_tasks` — `service_in(5000)` → `task 3`, `sum 5000`; `service_out(3000)` → `task 4`, `sum 3000`.
- [x] `test_x_report_returns_z_keys` — всі 8 ключів `Z_KEYS` цілі числа.
- [x] `test_close_shift_has_z_report_no` — `z_report_no == "Z-5"`.
- [x] `test_ping_numbers` — `{"fiscal_number": "VK123", "serial_number": "S9"}`.
- [x] `test_default_and_custom_base_url` — без `api_url` — `https://kasa.vchasno.ua/api/v3/fiscal/execute`; з `api_url` — він.
- [x] `test_token_not_in_error_text` — `errortxt` з токеном → маска `***`.
- [x] `test_registered`.

## Поза межами
Імпортер — ROZ-034.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
