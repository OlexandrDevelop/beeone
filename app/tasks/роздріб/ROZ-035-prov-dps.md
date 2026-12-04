---
id: ROZ-035
title: Провайдер ПРРО ДПС — реалізація FiscalDevice: підписання КЕП, зміна, чек, повернення, службові операції, X/Z, офлайн
kind: integration
docs: роздріб/фіскальні-пристрої.md, роздріб/перерахування.md
sections: Фіскальні пристрої › Ключ КЕП для ПРРО ДПС, Адреса API, Дозволити офлайн-режим; Перерахування › Провайдер фіскалізації (ПРРО ДПС); Відкриті питання
depends: ROZ-030
needs: звітність/налаштування-подання.md
files: beeone_app/retail/fiscal/dps.py
tests: beeone_app/tests/retail/test_roz_035_prov_dps.py
---

# Провайдер ПРРО ДПС — реалізація FiscalDevice: підписання КЕП, зміна, чек, повернення, службові операції, X/Z, офлайн

## Мета
Клас `DpsDevice(BaseFiscalDevice)` виконує контракт `FiscalDevice` для програмного РРО у кабінеті платника ДПС: JSON за відкритим API, підписаний КЕП через контракт платформи `providers.signature.SignatureProvider`.

## Що зробити
Формат прийнято в цій задачі (звірити з офіційним API ДПС для ПРРО). Базова адреса: `api_url`, інакше `https://cabinet.tax.gov.ua/ws/api` (у `test_mode` — `https://test-cabinet.tax.gov.ua/ws/api`). Усі запити — `POST` з тілом = байти підписаного JSON (`SignatureProvider.sign(key, json_bytes)`), `Content-Type: application/octet-stream`; відповідь — підписаний JSON, який перевіряється `verify` (підпис відповіді недійсний → `FiscalError("Відповідь ДПС має недійсний підпис")`); у тестах підпис — `SignatureEmulator` платформи.
1. Ключ: `load_kep_key(kep_setting) -> ProviderKey` (адаптер; у тестах підміняється; реалізацію даватиме підсистема `звітність`, читання з налаштування подання); ключ і пароль не зберігаються й не логуються.
2. `open_shift`: `POST /fs/cmd`, JSON `{"Command": "OpenShift", "FiscalNumber": <fiscal_number>}` → `{"ShiftId", "OpenedAt"}` → `{shift_id, opened_at}`.
3. `sell`: `POST /fs/doc`, JSON `{"DocType": "Sale", "FiscalNumber", "LocalNumber": <лічильник>, "Id": receipt["id"], "CreatedAt": receipt["created_at"], "Rows": [{"Code","Name","Qty": quantity, "Price": копійки, "TaxGroup"}], "Pay": [{"Type": "Cash"|"Card", "Sum"}], "Total"}` → `{"FiscalCode", "FiscalDate", "Qr"}`; `LocalNumber` — послідовний номер документа на пристрої, зростає з 1 в межах зміни (`device.next_local_number()` зберігає лічильник у `Fiscal Device Setting`-незалежному `frappe.cache`, скидається при `open_shift`); обрив — `FiscalOffline` (повторна відправка тим самим `Id` і `CreatedAt` не створює дубля).
4. `refund`: `DocType: "Return"` + `"RelatedId"`; відповідь як у `sell`.
5. `service_in`/`service_out`: `/fs/doc`, `DocType: "ServiceIn"`/`"ServiceOut"`, `Sum` → `{"FiscalCode"}`.
6. `x_report`: `/fs/cmd` `{"Command": "XReport"}` → `{"SellCash","SellCard","ReturnCash","ReturnCard","ServiceIn","ServiceOut","ReceiptsCount","ReturnsCount"}` → `Z_KEYS`.
7. `close_shift`: `{"Command": "CloseShift"}` → ті самі ключі + `{"ZNumber"}` → `z_report_no`.
8. `ping`: `{"Command": "Ping"}` → `{"FiscalNumber","SerialNumber"}`.
9. Помилка ДПС: відповідь `{"Error": {"Code", "Message"}}` → `FiscalError("{Message}")`. Реєстрація `registry.PROVIDERS["dps_prro"]`.

## Тести
`StubTransport` + `SignatureEmulator`; тіла запитів розбираються `verify` у тесті.
- [x] `test_request_body_is_signed_json` — тіло `POST /fs/cmd` проходить `SignatureEmulator.verify`; розпакований JSON `{"Command": "OpenShift", "FiscalNumber": "4000123456"}`.
- [x] `test_key_never_logged_or_returned` — пароль ключа `kep-pass` відсутній у логері `beeone_providers` та в `repr(device)`.
- [x] `test_open_shift_result` — відповідь `{"ShiftId": "D-1", "OpenedAt": "2026-03-15T09:00:00"}` → `{"shift_id": "D-1", "opened_at": "2026-03-15T09:00:00"}`.
- [x] `test_sell_document_fields` — чек `u-1`, товар A1 кількість 2000 ціна 1250 група «А», готівка 2500 → у JSON `DocType "Sale"`, `Rows[0] == {"Code": "A1", "Name": "Хліб", "Qty": 2000, "Price": 1250, "TaxGroup": "А"}`, `Pay == [{"Type": "Cash", "Sum": 2500}]`, `Total == 2500`, `Id == "u-1"`.
- [x] `test_local_number_increments_per_shift` — два чеки → `LocalNumber` 1 і 2; після нового `open_shift` — знову 1.
- [x] `test_sell_result_mapping` — `{"FiscalCode": "DPS-55", "FiscalDate": "2026-03-15T10:00:00", "Qr": "https://cabinet.tax.gov.ua/q/55"}` → ключі `fiscal_code`, `fiscal_datetime`, `qr`.
- [x] `test_sell_offline_on_connection_loss` — `FiscalOffline`; повторний виклик із тим самим `Id`/`CreatedAt` дає ті ж значення полів у підписаному документі.
- [x] `test_refund_has_related_id`.
- [x] `test_service_documents` — `service_in(5000)` → `DocType "ServiceIn"`, `Sum 5000`; `service_out(3000)` → `ServiceOut`.
- [x] `test_x_report_maps_z_keys` — усі вісім значень.
- [x] `test_close_shift_z_number` — `ZNumber "7"` → `z_report_no == "7"`.
- [x] `test_error_response` — `{"Error": {"Code": 12, "Message": "Зміна не відкрита"}}` → `FiscalError("Зміна не відкрита")`.
- [x] `test_invalid_response_signature` — відповідь з пошкодженим підписом → «Відповідь ДПС має недійсний підпис».
- [x] `test_ping_numbers`.
- [x] `test_test_mode_url` — `test_mode` → URL з `test-cabinet.tax.gov.ua`.
- [x] `test_registered`.

## Поза межами
Читання ключа з налаштування подання (підсистема `звітність`); імпортер — ROZ-036; обмеження офлайну по годинах — перевіряє Чек (ROZ-079).

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
