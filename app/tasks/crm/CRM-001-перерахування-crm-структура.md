---
id: CRM-001
title: Перерахування підсистеми CRM — структура
kind: structure
docs: crm/перерахування.md
sections: Усі перерахування підсистеми
depends: FND-001, FND-003, FND-008
files: beeone_app/crm/enums.py, beeone_app/crm/translations/uk.csv
tests: beeone_app/tests/crm/test_crm_001_enums.py
---

# Перерахування підсистеми CRM — структура

## Мета
У модулі `crm` визначено всі перерахування станів лідів, видів подій, каналів розсилок та важливості завдань.

## Що зробити
1. Створити `beeone_app/crm/enums.py`: типи подій (`phone_call`, `meeting`, `email`, `message`), стани лідів, канали повідомлень (`email`, `sms`, `viber`).
2. Функції `options()`, `label()`, `default()`.
3. Переклади значень в `uk.csv`.

## Тести
- [x] `test_crm_enums_exist` — Перерахування CRM визначені.
- [x] `test_labels_uk` — Українські мітки присутні.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади нових рядків — у `beeone_app/crm/translations/uk.csv`.

## Поза межами
—
