---
id: ROZ-040
title: Каса РРО — поведінка полів шапки: заповнення, копіювання, «При зміні» організації, магазину, валюти, контрагента
kind: behavior
docs: роздріб/каси-рро.md
sections: Поведінка полів › Шапка › Код, Найменування, Організація, Торгова точка, Склад, Фіскальний пристрій, Каса організації, Валюта, Вид цін, Еквайрингова угода, Контрагент та договір, Напрям діяльності, Дозволити продаж з від'ємним залишком, Друкувати чек
depends: ROZ-003, FND-004
needs: компанія/налаштування-користувачів.md, компанія/константи.md, контрагенти/договори-контрагентів.md, компанія/структурні-одиниці.md, ціноутворення/види-цін.md
files: beeone_app/retail/doctype/pos_register/pos_register_form.py, beeone_app/retail/doctype/pos_register/pos_register.js, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_040_pos_register_behavior.py
---

# Каса РРО — поведінка полів шапки: заповнення, копіювання, «При зміні» організації, магазину, валюти, контрагента

## Мета
Форма «Каса РРО» заповнюється й перераховується за описом: від вибору магазину залежать склад і вид цін; зміна організації очищує залежні поля; копія отримує нову назву.

## Що зробити
Обробники FND-004 у `pos_register_form.py`:
1. `on_create`: `organization` — основна організація користувача; `currency` — валюта обліку (гривня); `allow_negative_stock = 0`; `print_receipt = 1`; `retail_customer` — предвизначений «Роздрібний покупець» (`predefined_id = retail_customer`) і `retail_contract` — його `main_contract` в організації; `business_line` — константа `default_business_line`; `cash_box` — каса організації у валюті каси, якщо така одна, інакше та, що має найменування «Основна каса»; `acquiring_contract` — якщо в організації одна еквайрингова угода; `fiscal_device` — єдиний пристрій організації, не позначений на видалення й не зайнятий іншою касою.
2. `on_change("organization")`: очищує `store`, `warehouse`, `fiscal_device`, `cash_box`, `acquiring_contract`, `retail_contract`; після очищення заново підставляє значення з п. 1 для нової організації.
3. `on_change("store")`: `warehouse = store`; `price_type` = `retail_price_type` магазину; `title` = «Каса {назва магазину}», якщо `title` порожній або автозаповнений.
4. `on_change("currency")`: очищує `cash_box`, після чого підставляє за п. 1.
5. `on_change("retail_customer")`: очищує `retail_contract`, підставляє `main_contract` нового контрагента в організації.
6. `on_change("fiscal_device")`, `on_change("price_type")`, `on_change("business_line")`, `on_change("acquiring_contract")`, `on_change("print_receipt")`, `on_change("allow_negative_stock")`: інших полів не змінюють (впливають на нові чеки).
7. `on_copy`: `code` новий; `title` = оригінал + « (копія)»; `fiscal_device` очищується (одна каса — один пристрій); ТЧ «Касири» копіюється.
8. `code` — 9-значний порядковий номер із ведучими нулями при першому записі.

## Тести
- [x] `test_defaults_on_create` — `organization`, `currency == "UAH"`, `allow_negative_stock == 0`, `print_receipt == 1`.
- [x] `test_retail_customer_and_contract_defaults` — `retail_customer` = «Роздрібний покупець», `retail_contract` = його основний договір.
- [x] `test_business_line_from_constant` — `business_line` = значення `default_business_line`.
- [x] `test_single_fiscal_device_autofilled` — один вільний пристрій → підставлено; два → порожньо; єдиний, зайнятий іншою касою → порожньо.
- [x] `test_cash_box_single_or_main` — одна каса в гривні → вона; дві каси, одна «Основна каса» → вона; дві без такої → порожньо.
- [x] `test_single_acquiring_contract_autofilled`.
- [x] `test_store_change_fills_warehouse_price_type_and_title` — магазин «Центр» з `retail_price_type = «Роздрібна»` → `warehouse == store`, `price_type == «Роздрібна»`, `title == "Каса Центр"`.
- [x] `test_store_change_keeps_manual_title` — вручну «Каса №1» → не змінюється.
- [x] `test_organization_change_clears_dependents` — зміна організації очищує магазин, склад, пристрій, касу, еквайринг, договір.
- [x] `test_currency_change_clears_cash_box`.
- [x] `test_retail_customer_change_resets_contract` — інший роздрібний контрагент → договір = його основний.
- [x] `test_copy` — `title == "Каса Центр (копія)"`, `fiscal_device` порожній, новий `code`, касири скопійовані.
- [x] `test_code_sequence` — `000000001`, `000000002`.

## Поза межами
Обмеження вибору — ROZ-041; перевірки — ROZ-042; ТЧ «Касири» — ROZ-043.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
