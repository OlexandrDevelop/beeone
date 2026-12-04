---
id: ROZ-030
title: Провайдери фіскалізації — спільна основа: реєстр, HTTP-транспорт, одиниці виміру, групи ПДВ, локальний код, заглушка транспорту
kind: integration
docs: роздріб/фіскальні-пристрої.md, роздріб/перерахування.md
sections: Фіскальні пристрої › Призначення; Перерахування › Провайдер фіскалізації, Режим мережі провайдера; Відкриті питання
depends: ROZ-001, ROZ-002, ROZ-023, FND-003
files: beeone_app/retail/fiscal/__init__.py, beeone_app/retail/fiscal/base.py, beeone_app/retail/fiscal/http.py, beeone_app/retail/fiscal/mapping.py, beeone_app/retail/fiscal/registry.py, beeone_app/tests/fiscal_stub.py
tests: beeone_app/tests/retail/test_roz_030_prov_base.py
---

# Провайдери фіскалізації — спільна основа: реєстр, HTTP-транспорт, одиниці виміру, групи ПДВ, локальний код, заглушка транспорту

## Мета
Усі три провайдери (Checkbox, Вчасно.Каса, ПРРО ДПС) будуються на одній основі: контракт `frappe.beeone.providers.fiscal.FiscalDevice`, HTTP-транспорт, який у тестах замінюється заглушкою без мережі, перетворення грошей/кількості/ПДВ і реєстр провайдерів.

## Що зробити
1. `beeone_app/retail/fiscal/http.py`: `HttpResponse(status: int, json: dict | None, text: str)`; `HttpTransport.request(method, url, headers=None, json=None, data=None, timeout=15) -> HttpResponse` (реалізація на `requests`; `requests.ConnectionError`/`Timeout` → `FiscalOffline`-кандидат: викидається `TransportDown`). `beeone_app/tests/fiscal_stub.py`: `StubTransport(routes)` — `routes` це `{(METHOD, url_suffix): response або callable(request)->response}`, записує `calls` (метод, URL, заголовки, тіло); не знайдений маршрут — `AssertionError`; `StubTransport.down()` — наступний виклик викидає `TransportDown`.
2. `beeone_app/retail/fiscal/base.py`: `BaseFiscalDevice(FiscalDevice)`: конструктор `(config: dict, transport)`, де `config` = `{fiscal_number, serial_number, license_key, provider_login, provider_password, api_url, test_mode, kep_setting}`; `ping() -> {fiscal_number, serial_number}` (абстрактний); допоміжні `_call(...)`, що: пише `log_call(name, method, ...)` платформи (секрети замасковані), перетворює `TransportDown` на `FiscalOffline` лише для `sell`/`refund` (параметр `offline_ok`), для решти — на `FiscalError("Немає зв'язку з сервером ПРРО")`, HTTP 4xx/5xx — на `FiscalError(<повідомлення провайдера без секретів>)`.
3. `beeone_app/retail/fiscal/mapping.py`: `to_minor(amount) -> int` (гривні → копійки, округлення «половина вгору», `12.345 → 1235`), `from_minor(int) -> Decimal`, `to_thousandths(qty) -> int` (`2.5 → 2500`), `vat_group(rate: int|None) -> str`: 20→«А», 7→«Б», 0→«В», без ПДВ (`None`)→«Г»; інша ставка — `FiscalError("Ставку ПДВ {rate}% не відображено в групах провайдера")`; `local_fiscal_code(register_code, shift_name, seq) -> str` = `OFF-{register_code}-{shift_name}-{seq:05d}`.
4. `beeone_app/retail/fiscal/registry.py`: `PROVIDERS = {"checkbox": …, "vchasno_kasa": …, "dps_prro": …}` та `IMPORTERS` (шляхи класів із ROZ-031…ROZ-036); `resolve_device(setting_name, transport=None)` читає `Fiscal Device Setting`, секрети — `get_secret`, повертає екземпляр: для `emulator` — `FiscalEmulator(number=fiscal_number, mode=frappe.flags.get("fiscal_emulator_mode", "ok"))`, **один екземпляр на пристрій у межах процесу** (щоб зберігався стан зміни; `reset_emulators()` скидає); `resolve_importer(provider)`.
5. У `beeone_app/retail/platform.py` змінні `FISCAL_PROVIDERS = {...}` і `RECEIPT_IMPORTERS = {...}` для хуків платформи `beeone_fiscal_providers`/`beeone_receipt_importers` (спільний `hooks.py` не змінюється; збирання цих змінних у хуки — доповнення FND-007, а `resolve_device` не залежить від нього).

## Тести
- [x] `test_to_minor_rounds_half_up` — `to_minor("12.345") == 1235`, `to_minor(100) == 10000`, `to_minor("0.01") == 1`.
- [x] `test_to_thousandths` — `2.5 → 2500`, `0.001 → 1`, `3 → 3000`.
- [x] `test_from_minor` — `from_minor(1235) == Decimal("12.35")`.
- [x] `test_vat_group_mapping` — 20→«А», 7→«Б», 0→«В», `None`→«Г».
- [x] `test_vat_group_unknown_rate` — 14 → «Ставку ПДВ 14% не відображено в групах провайдера».
- [x] `test_local_fiscal_code` — `local_fiscal_code("000000003", "ЗМ-0001", 7) == "OFF-000000003-ЗМ-0001-00007"`.
- [x] `test_stub_transport_records_calls` — після запиту `calls[0]` містить метод, URL, заголовки, тіло.
- [x] `test_stub_unknown_route_fails` — маршруту немає → `AssertionError`.
- [x] `test_transport_down_becomes_offline_for_sell` — тестовий нащадок `BaseFiscalDevice` + `down()` → `sell` піднімає `FiscalOffline`.
- [x] `test_transport_down_becomes_error_for_other_calls` — `open_shift` → `FiscalError("Немає зв'язку з сервером ПРРО")`.
- [x] `test_http_error_message_without_secret` — відповідь 400 `{"message": "bad key LK-SECRET-1"}` → `FiscalError` з текстом «bad key ***» (ключ є в `config`).
- [x] `test_resolve_device_emulator_same_instance` — двічі `resolve_device(name)` для емулятора повертає один об'єкт; `reset_emulators()` — новий.
- [x] `test_resolve_device_emulator_mode` — `frappe.flags.fiscal_emulator_mode = "offline"` → `sell` піднімає `FiscalOffline`.
- [x] `test_resolve_unknown_provider` — невідомий провайдер → помилка «Провайдер {p} не зареєстровано».
- [x] `test_log_call_masks_secrets` — виклик `_call` із `config["license_key"]` не залишає секрету в логері `beeone_providers`.

## Поза межами
Конкретні протоколи провайдерів — ROZ-031…ROZ-036.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
