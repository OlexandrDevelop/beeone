---
id: MAI-012
title: Амортизація — перевірки періоду й активів
kind: checks
docs: майно/нарахування-амортизації.md
sections: Перевірки при записі і проведенні
depends: MAI-006, MAI-011, FND-005
files: beeone_app/assets/doctype/depreciation/depreciation.py
tests: beeone_app/tests/assets/test_mai_012_depreciation_checks.py
---

# Амортизація — перевірки періоду й активів

## Мета
Реалізувати визначений checks сценарій точно за `docs/майно/нарахування-амортизації.md`, без зміни затверджених полів і формул.

## Що зробити
1. Одна організація/один period_month — не більше одного активного проведеного документа, concurrency-safe; period_month нормалізувати до 1 числа.
2. `amount` не перевищує дозволену вартість; cost/accumulated_before повинні збігатися з регістром; production method вимагає volume.
3. Заборона запису/проведення/скасування у закритому періоді, зміни поточної амортизації якщо наступний місяць уже нарахований.
4. Дослівні validation messages з docs; жодних прихованих автоматичних бухгалтерських проводок.

## Тести
- [x] `test_org_month_unique_concurrent` — Два одночасні docs за один org+month — тільки один.
- [x] `test_over_depreciation_error` — Сума > residual−L → «Амортизація в рядку {n} перевищує допустиму».
- [x] `test_stale_register_detected` — Зміна накопиченого зносу після формування → «Дані активу „{а}“ змінилися, оновіть рядок».
- [x] `test_production_volume_required` — Без volume повідомлення з docs.
- [x] `test_closed_period_blocks` — Закритий період заблокований для всіх команд.
- [x] `test_next_month_dependency` — Не дозволяти unpost попереднього місяця, якщо наступний уже існує.

## Критерії готовності
- Кожен наведений тест має конкретні вхідні дані, expected/actual і negative side effects; усі тести `tests` пройдені в зазначеному commit.
- Рецензент виконав повний набір тестів і підтвердив відповідність нормативним розділам `docs/`; одні лише чекбокси не означають PASS.

## Поза межами
Рухи MAI-013.
