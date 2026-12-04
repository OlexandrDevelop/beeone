---
id: ROZ-303
title: РМК — екран «як у супермаркеті», кошик, клавіші, сканер будь-якого типу, ваговий штрихкод, журнал дій
kind: behavior
docs: роздріб/робоче-місце-касира.md
sections: Екран («як у супермаркеті»); Клавіші; Сканер штрихкоду; Поле сканування / пошуку (`scan_input`); Кошик (рядки чека); Журнал дій
depends: ROZ-011, ROZ-300, ROZ-302
needs: роздріб/чек.md#behavior, номенклатура/штрихкоди.md
files: beeone_app/retail/page/pos_workplace/pos_workplace.js, beeone_app/retail/page/pos_workplace/pos_workplace.py, beeone_app/retail/page/pos_workplace/pos_workplace.css, beeone_app/retail/page/pos_workplace/pos_log_client.js, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_303_rmk_screen.py
---

# РМК — екран «як у супермаркеті», кошик, клавіші, сканер будь-якого типу, ваговий штрихкод, журнал дій

## Мета
Сторінка РМК з розкладкою, клавішами й поведінкою кошика за описом; будь-який клавіатурний сканер працює без налаштувань; клієнтський журнал подій (пакети, офлайн-буфер, необроблені помилки) пише в POS Event Log.

## Що зробити
1. Розкладка розділу «Екран»: верхня смуга, кошик, «До сплати», цифрова клавіатура, кнопки; мінімум 1024×768, кнопки ≥ 48×48.
2. Клавіші за таблицею «Клавіші»; фокус повертається в поле сканування після кожної дії.
3. Сканер: глобальне перехоплення швидкого введення (< 50 мс між символами, Enter або пауза 100 мс), без втрати фокусу; `*n` — кількість; ваговий EAN-13 (20–29: 5 цифр коду, 5 — вага в г, обов’язкова контрольна цифра GS1 mod 10; пошук за 7-значним шаблоном PPCCCCC). Контракт Team Lead T-2601; діапазон — [GS1](https://www.gs1.org/docs/barcodes/GS1_General_Specifications.pdf).
4. Серверні методи сторінки: `scan(pos_register, code, qty)` → рядок (товар, ціна, ПДВ) або «Штрихкод {к} не знайдено» / «Для „{н}“ не задано ціну»; `search(text)`; зміни кошика — через чернетку чека (поведінка ТЧ чека).
5. `pos_log_client.js`: сеанс UUID, `seq`, пакети до 50 подій / 2 с, негайно — помилки, буфер у `localStorage` до 5 000 з `log.dropped`, `window.onerror`/`unhandledrejection` → `session.error`; події груп «Сеанс», «Сканування й пошук», «Кошик».

## Тести
- [ ] `test_scan_barcode_adds_line` — штрихкод → рядок з ціною виду цін каси.
- [ ] `test_scan_same_item_increments` — повторний скан → кількість +1.
- [ ] `test_scan_qty_prefix` — `*3` → кількість 3.
- [ ] `test_scan_not_found_message` — «Штрихкод {к} не знайдено».
- [ ] `test_scan_no_price_message` — «Для „{н}“ не задано ціну».
- [ ] `test_weighted_barcode` — `2012345012349`→ товар з кодом 12345, вага 1,234 кг.
- [ ] `test_search_by_name_and_sku` — пошук за назвою й артикулом.
- [ ] `test_scan_writes_events` — `scan.input`/`scan.found`/`scan.not_found` у журналі з сеансом.
- [ ] `test_cart_qty_remove_events` — зміна кількості й видалення пишуть `cart.qty`/`cart.remove`.
- [ ] `test_page_assets` — сторінка підключає `pos_log_client.js` і стилі.

## Поза межами
Оплата — ROZ-304; команди зміни — ROZ-305; браузерна перевірка — e2e ROZ-305.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
