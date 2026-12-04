---
id: ROZ-043
title: Каса РРО — ТЧ «Касири»: заповнення, обмеження вибору, перевірки
kind: checks
docs: роздріб/каси-рро.md
sections: Табличні частини › Касири; Поведінка полів › ТЧ Касири
depends: ROZ-003, ROZ-040, FND-004, FND-005
needs: зарплата/співробітники.md, компанія/користувачі.md
files: beeone_app/retail/doctype/pos_register/pos_register_form.py, beeone_app/retail/doctype/pos_register/pos_register.py, beeone_app/retail/translations/uk.csv
tests: beeone_app/tests/retail/test_roz_043_pos_register_cashiers.py
---

# Каса РРО — ТЧ «Касири»: заповнення, обмеження вибору, перевірки

## Мета
Касирів каси можна додавати лише з роллю «Касир», без дублів, з пов'язаним співробітником і правами на закриття та повернення.

## Що зробити
1. Нова строка: `can_close_shift = 1`, `can_refund = 0`.
2. `on_change("cashiers.user")`: `employee` = співробітник, пов'язаний з користувачем (якщо є).
3. `@choice("POS Register", "cashiers.user")`: активні користувачі з роллю «Касир», ще не додані в цю ТЧ.
4. `@choice("POS Register", "cashiers.employee")`: співробітники організації каси.
5. Перевірки `validate`: роль — «Користувач „{у}“ не має ролі „Касир“»; дублікат — «Касир уже доданий»; співробітник з іншої організації — «Співробітник „{с}“ не належить організації каси».
6. Права `can_close_shift`/`can_refund` перевіряються документами Зміна, Повернення (ROZ-051, ROZ-106).

## Тести
- [x] `test_row_defaults` — новий рядок: закривати зміну — так; повернення — ні.
- [x] `test_employee_filled_from_user` — користувач пов'язаний із співробітником «Іваненко І.» → `employee` заповнено.
- [x] `test_employee_empty_when_user_unlinked`.
- [x] `test_user_without_role_rejected` — «Користувач „petro@example.com“ не має ролі „Касир“».
- [x] `test_duplicate_cashier_rejected` — «Касир уже доданий».
- [x] `test_choice_excludes_added_and_inactive` — у списку немає вже доданого і вимкненого користувача.
- [x] `test_employee_other_org_rejected` — «Співробітник „Сидоренко С.“ не належить організації каси».
- [x] `test_cashier_with_role_saves`.

## Поза межами
Перевірка права конкретної дії — задачі документів.

## Критерії готовності
- Усі тести файлу `tests` зелені; кожен тест ≤ 20 с, увесь файл ≤ 2 хв.
- Усі нові рядки мають переклади в `uk.csv` модуля.
