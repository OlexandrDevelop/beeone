---
id: ROZ-031
title: Провайдер Checkbox — реалізація FiscalDevice (зміна, чек, повернення, службові операції, X/Z) на заглушці HTTP
kind: integration
docs: роздріб/фіскальні-пристрої.md, роздріб/перерахування.md
sections: Фіскальні пристрої › Призначення, Ключ ліцензії, Логін, Пароль, Адреса API, Тестовий режим; Перерахування › Провайдер фіскалізації (Checkbox)
depends: ROZ-030
files: beeone_app/retail/fiscal/checkbox.py
tests: beeone_app/tests/retail/test_roz_031_prov_checkbox.py
---

# Провайдер Checkbox — реалізація FiscalDevice (зміна, чек, повернення, службові операції, X/Z) на заглушці HTTP

## Мета
Клас `CheckboxDevice(BaseFiscalDevice)` виконує контракт платформи `FiscalDevice` для Checkbox; усі виклики перевіряються на `StubTransport` без мережі.

## Що зробити
Формат обміну — прийнятий у цій задачі (звірити з документацією сервісу при інтеграції; тест фіксує саме його). Базова адреса: `api_url`, або `https://api.checkbox.in.ua/api/v1`, а в `test_mode` — `https://dev-api.checkbox.in.ua/api/v1`. Усі виклики крім входу мають заголовки `X-License-Key: <license_key>` і `Authorization: Bearer <token>`.
1. Вхід: `POST /cashier/signin` `{"login", "password"}` → `{"access_token"}`; токен кешується в екземплярі; відповідь 401 на будь-який виклик — один повторний вхід, далі `FiscalError`.
2. `open_shift`: `POST /shifts` → `{"id", "opened_at"}` → `{"shift_id": id, "opened_at": opened_at}`.
3. `sell(receipt)`: `POST /receipts/sell` з тілом `{"id": receipt["id"], "goods": [{"good": {"code", "name", "price"}, "quantity", "taxes": [<код групи>]}], "payments": [{"type": "CASH"|"CASHLESS", "value"}]}`; для кожного товару `name` береться з `goods[i]["name"]`, ціна — копійки, кількість — тисячні (як у нейтральному вигляді); відповідь `{"id", "fiscal_code", "fiscal_date"}` → `{"fiscal_code", "fiscal_datetime": fiscal_date, "qr": "https://check.checkbox.in.ua/<id>"}`. Нульова сума оплати виду не передається.
4. `refund(receipt)`: `POST /receipts/return` з тим самим тілом плюс `"related_receipt_id": receipt["related_id"]`; відповідь як у `sell`.
5. `service_in(amount)` / `service_out(amount)`: `POST /receipts/service` `{"payment": {"type": "CASH", "value": ±amount}}` (внесення — плюс, видача — мінус) → `{"fiscal_code"}`.
6. `x_report()`: `POST /reports` → `{"payments": [{"type": "CASH"|"CASHLESS", "sell_sum", "return_sum", "service_in", "service_out"}], "sell_receipts_count", "return_receipts_count"}` → ключі `Z_KEYS`: `sell_cash`, `return_cash`, `service_in`, `service_out` — з рядка `CASH`; `sell_card`, `return_card` — з `CASHLESS`; `receipts_count`, `returns_count` — з лічильників.
7. `close_shift()`: `POST /shifts/close` → `{"z_report": {<як у x_report>, "serial": "<номер>"}}` → ключі `Z_KEYS` + `z_report_no = serial`.
8. `ping()`: `GET /cashier/me` → `{"id", "organization": {"edrpou"}}`, `{"fiscal_number": config.fiscal_number, "serial_number": config.serial_number}` без змін, якщо вони задані; інакше `fiscal_number` — з поля `cash_register.fiscal_number` відповіді `GET /cash-registers/info`, `serial_number` — з `cash_register.number`.
9. `send_receipt_email(receipt_id, email)`: `POST /receipts/<id>/email` `{"email"}` (електронний чек, використовує Чек).
10. Помилки: відповідь 4xx/5xx з `{"message": "..."}` → `FiscalError(message)` (через основу); обрив з'єднання — `FiscalOffline` лише для `sell`/`refund`.
11. Реєстрація в `registry.PROVIDERS["checkbox"]`.

## Тести
Усі через `StubTransport`; `config`: ліцензія `LK-SECRET-1`, логін `cashier1`, пароль `hunter2`.
- [x] `test_signin_then_open_shift` — перший виклик робить `POST /cashier/signin` з `{"login": "cashier1", "password": "hunter2"}`, потім `POST /shifts`; результат `{"shift_id": "SH-1", "opened_at": "2026-03-15T09:00:00"}`.
- [x] `test_headers_have_license_and_bearer` — заголовки: `X-License-Key == "LK-SECRET-1"`, `Authorization == "Bearer TOKEN-1"`.
- [x] `test_token_cached` — два виклики → один `signin`.
- [x] `test_relogin_once_on_401` — перша відповідь 401 → повторний `signin` і повторний виклик успішні; друга 401 → `FiscalError`.
- [x] `test_sell_payload` — чек `{id: "u-1", goods: [{code: "A1", name: "Хліб", quantity: 2000, price: 1250, vat_group: "А"}], payments: {cash: 2500, card: 0}, total: 2500}` → тіло `goods[0] = {"good": {"code": "A1", "name": "Хліб", "price": 1250}, "quantity": 2000, "taxes": ["А"]}`, `payments == [{"type": "CASH", "value": 2500}]`.
- [x] `test_sell_mixed_payments` — готівка 1000, картка 1500 → два елементи `CASH 1000` і `CASHLESS 1500`.
- [x] `test_sell_result_mapping` — відповідь `{"id": "r-9", "fiscal_code": "FC-123", "fiscal_date": "2026-03-15T10:00:01"}` → `{"fiscal_code": "FC-123", "fiscal_datetime": "2026-03-15T10:00:01", "qr": "https://check.checkbox.in.ua/r-9"}`.
- [x] `test_sell_offline_on_connection_loss` — `down()` → `FiscalOffline`.
- [x] `test_refund_has_related_receipt` — тіло `POST /receipts/return` містить `related_receipt_id`.
- [x] `test_service_in_positive_out_negative` — `service_in(5000)` → `value 5000`; `service_out(3000)` → `value -3000`.
- [x] `test_x_report_maps_z_keys` — відповідь з `CASH {sell_sum: 10000, return_sum: 500, service_in: 2000, service_out: 1000}`, `CASHLESS {sell_sum: 7000, return_sum: 0}`, лічильники 5 і 1 → `sell_cash=10000, sell_card=7000, return_cash=500, return_card=0, service_in=2000, service_out=1000, receipts_count=5, returns_count=1`.
- [x] `test_close_shift_returns_z_report_no` — `z_report.serial = "Z-17"` → `z_report_no == "Z-17"`, усі `Z_KEYS` присутні.
- [x] `test_ping_keeps_configured_numbers`.
- [x] `test_ping_reads_numbers_when_missing` — `config.fiscal_number=""` → береться з відповіді.
- [x] `test_send_receipt_email` — `POST /receipts/r-9/email` з `{"email": "a@b.ua"}`.
- [x] `test_error_message_from_provider` — 400 `{"message": "Зміна вже відкрита"}` → `FiscalError("Зміна вже відкрита")`.
- [x] `test_secrets_absent_from_exceptions_and_logs` — помилка з відповіді, що містить `LK-SECRET-1` і `hunter2`, не залишає їх у тексті виключення.
- [x] `test_test_mode_uses_dev_url` — `test_mode=True` → URL починається з `https://dev-api.checkbox.in.ua/api/v1`; `api_url` задано → використовується він.
- [x] `test_registered_in_registry` — `resolve_device` для пристрою `checkbox` повертає `CheckboxDevice`.

## Поза межами
Імпорт уже фіскалізованих чеків — ROZ-032.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
