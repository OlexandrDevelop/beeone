---
id: BUH-005
title: Параметри бухобліку — регістр відомостей «Ledger Policy» і зріз на дату
kind: structure
docs: бухоблік/параметри-бухобліку.md
sections: Призначення; Структура; Хто пише; Контроль; Підсумки та продуктивність; Типові запити
depends: BUH-006, FND-006, FND-007
needs: компанія/організації.md
files: beeone_app/ledger/doctype/ledger_policy/ledger_policy.json, beeone_app/ledger/doctype/ledger_policy/ledger_policy.py, beeone_app/ledger/policy.py, beeone_app/ledger/platform.py, beeone_app/tests/factories/ledger.py
tests: beeone_app/tests/ledger/test_buh_005_ledger_policy_structure.py
---

# Параметри бухобліку — регістр відомостей «Ledger Policy» і зріз на дату

## Мета
Є періодичний регістр відомостей параметрів бухобліку організації й функція зрізу останніх на дату, якою користуються проводки, закриття й звіти.

## Що зробити
1. Регістр `Ledger Policy` (запис `Register`, вид `Information: Periodic`, незалежний — без реєстратора): вимір `organization` (Link `Organization`, обов'язковий, RLS за організаціями — `restrict_rows`), період `period` (Date, завжди перше число місяця), ресурси `ledger_enabled` (Check), `statement_form` (Select `STATEMENT_FORM`), `result_closing_period` (Select `RESULT_CLOSING_PERIOD`), реквізит `comment` (Data 250). Ключ — (`organization`, `period`) унікальний. Підсумків немає.
2. Індекс (організація, період) — механізм платформи; права: читання — ролі бухобліку, запис — Бухгалтер, Адміністратор.
3. `beeone_app/ledger/policy.py`: `policy_on(organization, date) -> dict | None` — зріз останніх (`slice_last`) на дату; немає запису — `None`; `ledger_enabled_on(organization, date) -> bool` (немає запису → `False`); кешується на час транзакції (`frappe.local`); `organizations_with_ledger(date) -> list[str]` — організації, що ведуть бухоблік на дату.
4. `DESK["ledger"]` доповнити `Ledger Policy`; фабрика `make_ledger_policy(organization=None, period=None, **values)`; команда «Параметри бухобліку» в картці організації — рядок у `platform.py` (`FORM_LINKS` не потрібен: кнопка підключається `beeone_app/ledger/public/js/organization_policy.js`).

## Тести
- [x] `test_register_kind_periodic` — регістр має вид `Information: Periodic`, без реєстратора; вимір `organization`, ресурси за описом.
- [x] `test_slice_last_returns_latest_before_date` — записи з `period` 2026-01-01 (`quarter`) і 2026-04-01 (`month`): зріз на 2026-03-31 → `quarter`, на 2026-04-01 → `month`.
- [x] `test_no_record_means_disabled` — організація без записів: `policy_on(...) is None`, `ledger_enabled_on(...) is False`.
- [x] `test_ledger_enabled_on_true` — запис з `ledger_enabled = 1` від 2026-01-01: `ledger_enabled_on(org, "2026-02-10")` істинне, на 2025-12-31 — ні.
- [x] `test_organizations_with_ledger` — дві організації, лише в однієї запис з «так» → список з однієї.
- [x] `test_cache_within_transaction` — другий виклик у тій самій транзакції не робить SQL-запиту (лічильник запитів).
- [x] `test_rls_by_organization` — користувач з обмеженням на організацію A не бачить записи організації B.
- [x] `test_unique_key_enforced_in_db` — два записи з однаковими (організація, період) відхиляються унікальним індексом.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен ≤ 20 с.
- Переклади всіх нових рядків — у `beeone_app/ledger/translations/uk.csv`.

## Поза межами
Поведінка полів і перевірки форми запису — BUH-040, BUH-041.
