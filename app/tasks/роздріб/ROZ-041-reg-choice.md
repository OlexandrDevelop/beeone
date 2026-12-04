---
id: ROZ-041
title: Каса РРО — обмеження вибору полів шапки з серверною перевіркою
kind: checks
docs: роздріб/каси-рро.md
sections: Поведінка полів › Шапка › Обмеження вибору (Організація, Торгова точка, Склад, Фіскальний пристрій, Каса організації, Валюта, Вид цін, Еквайрингова угода, Контрагент та договір, Напрям діяльності)
depends: ROZ-003, ROZ-002, FND-005
needs: компанія/структурні-одиниці.md, ціноутворення/види-цін.md, гроші/еквайрингові-договори.md, компанія/каси.md, фінанси/напрями-діяльності.md
files: beeone_app/retail/doctype/pos_register/pos_register_form.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_041_pos_register_choice.py
---

# Каса РРО — обмеження вибору полів шапки з серверною перевіркою

## Мета
Список вибору полів каси показує лише допустимі значення, а сервер відхиляє запис з іншим значенням (форма, API, імпорт).

## Що зробити
`@choice("POS Register", …)` (FND-005), фільтри й повідомлення:
1. `store`: `unit_type = "retail_store"`, `retail_point_kind = "automated"`, `organization` = організація каси; повідомлення «Магазин „{м}“ не автоматизована торгова точка».
2. `warehouse`: `unit_type` у (`warehouse`, `retail_store`), та ж організація; «Склад „{с}“ належить іншій організації».
3. `fiscal_device`: та ж організація, `deletion_mark = 0`, не вказаний в іншій касі (цей же запис при редагуванні дозволений); «Пристрій „{п}“ використовується касою „{к}“».
4. `cash_box`: та ж організація і `currency` каси РРО; «Каса „{к}“ має іншу валюту».
5. `currency`: лише валюта обліку (гривня); «Каса РРО працює тільки в національній валюті».
6. `price_type`: `for_sale = 1`, `amount_includes_vat = 1`, валюта = валюта каси; «Вид цін „{в}“ не підходить для роздрібу».
7. `acquiring_contract`: угоди організації; «Угода „{у}“ належить іншій організації».
8. `retail_customer`: предвизначений «Роздрібний покупець» або контрагент з ознакою роздрібного покупця (`is_retail = 1`); `retail_contract`: договори цього контрагента в організації; «Договір „{д}“ не належить контрагенту».
9. `business_line`: лише активні (`deletion_mark = 0`, `is_inactive = 0`).
10. `organization`: доступні за RLS користувача.

## Тести
- [x] `test_store_must_be_automated_retail` — склад-«підрозділ» або неавтоматизований магазин → «Магазин „Лоток“ не автоматизована торгова точка»; автоматизований проходить.
- [x] `test_store_of_other_organization_rejected`.
- [x] `test_warehouse_types` — підрозділ відхиляється, склад і магазин проходять.
- [x] `test_warehouse_other_org_rejected` — «Склад „Склад-2“ належить іншій організації».
- [x] `test_fiscal_device_other_org_rejected`.
- [x] `test_fiscal_device_used_by_other_register` — «Пристрій „Checkbox 1“ використовується касою „Каса Центр“».
- [x] `test_fiscal_device_own_value_allowed_on_resave`.
- [x] `test_cash_box_other_currency_rejected` — «Каса „Валютна“ має іншу валюту».
- [x] `test_currency_only_uah` — USD → «Каса РРО працює тільки в національній валюті».
- [x] `test_price_type_must_be_sale_with_vat` — закупівельний або без ПДВ відхиляється «Вид цін „Закупівельна“ не підходить для роздрібу».
- [x] `test_acquiring_other_org_rejected`.
- [x] `test_retail_contract_must_belong_to_customer` — «Договір „Д-7“ не належить контрагенту».
- [x] `test_business_line_inactive_rejected`.
- [x] `test_choice_filters_in_form` — `choice_filters(doc, "store")` повертає фільтри п. 1.

## Поза межами
Унікальність і заборони при відкритій зміні — ROZ-042.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
