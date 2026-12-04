# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import unittest

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    from beeone_app.ledger import enums
except (ImportError, ModuleNotFoundError):
    enums = None


class TestBuh006EnumsStructure(HiveFirmTestCase):
    """Червоні тести для BUH-006: Перерахування бухобліку — 7 переліків з перекладом."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.ledger.enums is not implemented yet")
        return enums

    def _get_enum(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(f"Constant '{name}' is not defined in beeone_app.ledger.enums")
        return getattr(mod, name)

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(f"Function '{name}' is not defined in beeone_app.ledger.enums")
        return getattr(mod, name)

    def _extract_pairs(self, enum_obj) -> list[tuple[str, str]]:
        if isinstance(enum_obj, (tuple, list)):
            pairs = []
            for item in enum_obj:
                if isinstance(item, (tuple, list)) and len(item) >= 2:
                    pairs.append((str(item[0]), str(item[1])))
                else:
                    raise TypeError(f"Expected pair (id, label) in enum, got: {item!r}")
            return pairs
        if isinstance(enum_obj, dict):
            return [(str(k), str(v)) for k, v in enum_obj.items()]
        raise TypeError(f"Unsupported enum structure type: {type(enum_obj)}")

    def _get_default(self, enum_obj, const_name: str) -> str:
        mod = self._require_enums()
        if hasattr(mod, "default") and callable(getattr(mod, "default")):
            default_fn = getattr(mod, "default")
            try:
                val = default_fn(enum_obj)
                if val is not None:
                    return str(val)
            except Exception:
                pass
            for name_arg in [const_name, const_name.lower()]:
                try:
                    val = default_fn(name_arg)
                    if val is not None:
                        return str(val)
                except Exception:
                    pass
        for attr in [f"{const_name}_DEFAULT", f"DEFAULT_{const_name}"]:
            if hasattr(mod, attr):
                return str(getattr(mod, attr))
        if hasattr(enum_obj, "default"):
            return str(getattr(enum_obj, "default"))
        raise AssertionError(
            f"Default value for {const_name} not found (checked default({const_name}), "
            f"{const_name}_DEFAULT, DEFAULT_{const_name})"
        )

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "ledger"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            return {}
        translations = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def _check_uk_translations(self, expected_pairs: list[tuple[str, str]]):
        translations = self._load_uk_translations()
        for ident, label in expected_pairs:
            self.assertIn(
                ident,
                translations,
                f"Translation key '{ident}' not found in beeone_app/ledger/translations/uk.csv",
            )
            norm_actual = translations[ident].replace("«", "").replace("»", "").strip()
            norm_expected = label.replace("«", "").replace("»", "").strip()
            self.assertEqual(
                norm_actual,
                norm_expected,
                f"Translation for '{ident}' in uk.csv is '{translations[ident]}', expected '{label}'",
            )

    def test_account_kind_values(self):
        """test_account_kind_values — ACCOUNT_KIND містить рівно active, passive, active_passive у цьому порядку."""
        account_kind = self._get_enum("ACCOUNT_KIND")
        label_fn = self._get_func("label")

        pairs = self._extract_pairs(account_kind)
        ids = [p[0] for p in pairs]
        self.assertEqual(
            ids,
            ["active", "passive", "active_passive"],
            f"ACCOUNT_KIND must contain exactly active, passive, active_passive in order, got {ids}",
        )
        self.assertEqual(len(pairs), 3)

        self.assertEqual(label_fn(account_kind, "active"), "Активний")
        self.assertEqual(label_fn(account_kind, "passive"), "Пасивний")
        self.assertEqual(label_fn(account_kind, "active_passive"), "Активно-пасивний")

        expected_pairs = [
            ("active", "Активний"),
            ("passive", "Пасивний"),
            ("active_passive", "Активно-пасивний"),
        ]
        self._check_uk_translations(expected_pairs)

    def test_entry_side_values(self):
        """test_entry_side_values — ENTRY_SIDE = debit, credit; label(ENTRY_SIDE, "debit") == "Дебет"."""
        entry_side = self._get_enum("ENTRY_SIDE")
        label_fn = self._get_func("label")

        pairs = self._extract_pairs(entry_side)
        ids = [p[0] for p in pairs]
        self.assertEqual(
            ids,
            ["debit", "credit"],
            f"ENTRY_SIDE must contain debit, credit in order, got {ids}",
        )
        self.assertEqual(len(pairs), 2)

        self.assertEqual(label_fn(entry_side, "debit"), "Дебет")
        self.assertEqual(label_fn(entry_side, "credit"), "Кредит")

        expected_pairs = [
            ("debit", "Дебет"),
            ("credit", "Кредит"),
        ]
        self._check_uk_translations(expected_pairs)

    def test_statement_form_labels(self):
        """test_statement_form_labels — label(STATEMENT_FORM, "small") == "Мала (НП(С)БО 25, форми 1-м, 2-м)"; три значення."""
        statement_form = self._get_enum("STATEMENT_FORM")
        label_fn = self._get_func("label")

        pairs = self._extract_pairs(statement_form)
        ids = [p[0] for p in pairs]
        self.assertEqual(
            ids,
            ["full", "small", "micro"],
            f"STATEMENT_FORM must contain full, small, micro in order, got {ids}",
        )
        self.assertEqual(len(pairs), 3)

        small_label = label_fn(statement_form, "small")
        self.assertIn(
            small_label,
            [
                "Мала (НП(С)БО 25, форми 1-м, 2-м)",
                "«Мала (НП(С)БО 25, форми 1-м, 2-м)»",
            ],
        )

        full_label = label_fn(statement_form, "full")
        self.assertIn(
            full_label,
            [
                "Повна (НП(С)БО 1)",
                "«Повна (НП(С)БО 1)»",
            ],
        )

        micro_label = label_fn(statement_form, "micro")
        self.assertIn(
            micro_label,
            [
                "Мікро (НП(С)БО 25, форми 1-мс, 2-мс)",
                "«Мікро (НП(С)БО 25, форми 1-мс, 2-мс)»",
            ],
        )

        expected_pairs = [
            ("full", "Повна (НП(С)БО 1)"),
            ("small", "Мала (НП(С)БО 25, форми 1-м, 2-м)"),
            ("micro", "Мікро (НП(С)БО 25, форми 1-мс, 2-мс)"),
        ]
        self._check_uk_translations(expected_pairs)

    def test_result_closing_period_default_month(self):
        """test_result_closing_period_default_month — значення month, quarter, year; значення за замовчуванням month."""
        result_closing_period = self._get_enum("RESULT_CLOSING_PERIOD")
        label_fn = self._get_func("label")

        pairs = self._extract_pairs(result_closing_period)
        ids = [p[0] for p in pairs]
        self.assertEqual(
            ids,
            ["month", "quarter", "year"],
            f"RESULT_CLOSING_PERIOD must contain month, quarter, year in order, got {ids}",
        )
        self.assertEqual(len(pairs), 3)

        self.assertEqual(label_fn(result_closing_period, "month"), "Щомісяця")
        self.assertEqual(label_fn(result_closing_period, "quarter"), "Щокварталу")
        self.assertEqual(label_fn(result_closing_period, "year"), "Щороку")

        default_val = self._get_default(result_closing_period, "RESULT_CLOSING_PERIOD")
        self.assertEqual(default_val, "month")

        expected_pairs = [
            ("month", "Щомісяця"),
            ("quarter", "Щокварталу"),
            ("year", "Щороку"),
        ]
        self._check_uk_translations(expected_pairs)

    def test_closing_step_six_values(self):
        """test_closing_step_six_values — шість кроків у порядку check, cost_adjustment, fx_revaluation, production_costs, close_income_expense, close_result."""
        closing_step = self._get_enum("CLOSING_STEP")
        label_fn = self._get_func("label")

        pairs = self._extract_pairs(closing_step)
        ids = [p[0] for p in pairs]
        expected_ids = [
            "check",
            "cost_adjustment",
            "fx_revaluation",
            "production_costs",
            "close_income_expense",
            "close_result",
        ]
        self.assertEqual(ids, expected_ids)
        self.assertEqual(len(pairs), 6)

        self.assertEqual(label_fn(closing_step, "check"), "Перевірка")
        self.assertEqual(label_fn(closing_step, "cost_adjustment"), "Коригування собівартості")
        self.assertEqual(label_fn(closing_step, "fx_revaluation"), "Курсові різниці")
        self.assertEqual(label_fn(closing_step, "production_costs"), "Розподіл виробничих витрат")
        self.assertEqual(label_fn(closing_step, "close_income_expense"), "Закриття доходів і витрат")
        self.assertEqual(label_fn(closing_step, "close_result"), "Закриття рахунку 79")

        expected_pairs = [
            ("check", "Перевірка"),
            ("cost_adjustment", "Коригування собівартості"),
            ("fx_revaluation", "Курсові різниці"),
            ("production_costs", "Розподіл виробничих витрат"),
            ("close_income_expense", "Закриття доходів і витрат"),
            ("close_result", "Закриття рахунку 79"),
        ]
        self._check_uk_translations(expected_pairs)

    def test_closing_step_state_values(self):
        """test_closing_step_state_values — п'ять станів pending, done, warning, error, skipped."""
        closing_step_state = self._get_enum("CLOSING_STEP_STATE")
        label_fn = self._get_func("label")

        pairs = self._extract_pairs(closing_step_state)
        ids = [p[0] for p in pairs]
        expected_ids = ["pending", "done", "warning", "error", "skipped"]
        self.assertEqual(ids, expected_ids)
        self.assertEqual(len(pairs), 5)

        self.assertEqual(label_fn(closing_step_state, "pending"), "Не виконано")
        self.assertEqual(label_fn(closing_step_state, "done"), "Виконано")
        self.assertEqual(label_fn(closing_step_state, "warning"), "Виконано з попередженнями")
        self.assertEqual(label_fn(closing_step_state, "error"), "Помилка")
        self.assertEqual(label_fn(closing_step_state, "skipped"), "Не потрібен")

        expected_pairs = [
            ("pending", "Не виконано"),
            ("done", "Виконано"),
            ("warning", "Виконано з попередженнями"),
            ("error", "Помилка"),
            ("skipped", "Не потрібен"),
        ]
        self._check_uk_translations(expected_pairs)

    def test_expense_element_default_other(self):
        """test_expense_element_default_other — п'ять елементів; значення за замовчуванням other."""
        expense_element = self._get_enum("EXPENSE_ELEMENT")
        label_fn = self._get_func("label")

        pairs = self._extract_pairs(expense_element)
        ids = [p[0] for p in pairs]
        expected_ids = ["materials", "labour", "social", "depreciation", "other"]
        self.assertEqual(ids, expected_ids)
        self.assertEqual(len(pairs), 5)

        self.assertEqual(label_fn(expense_element, "materials"), "Матеріальні затрати")
        self.assertEqual(label_fn(expense_element, "labour"), "Витрати на оплату праці")
        self.assertEqual(label_fn(expense_element, "social"), "Відрахування на соціальні заходи")
        self.assertEqual(label_fn(expense_element, "depreciation"), "Амортизація")
        self.assertEqual(label_fn(expense_element, "other"), "Інші операційні витрати")

        default_val = self._get_default(expense_element, "EXPENSE_ELEMENT")
        self.assertEqual(default_val, "other")

        expected_pairs = [
            ("materials", "Матеріальні затрати"),
            ("labour", "Витрати на оплату праці"),
            ("social", "Відрахування на соціальні заходи"),
            ("depreciation", "Амортизація"),
            ("other", "Інші операційні витрати"),
        ]
        self._check_uk_translations(expected_pairs)

    def test_account_purpose_eight_values(self):
        """test_account_purpose_eight_values — вісім призначень; label(ACCOUNT_PURPOSE, "consigned_stock") == "Запаси, передані на комісію"."""
        account_purpose = self._get_enum("ACCOUNT_PURPOSE")
        label_fn = self._get_func("label")

        pairs = self._extract_pairs(account_purpose)
        ids = [p[0] for p in pairs]
        expected_ids = [
            "stock",
            "revenue",
            "cost_of_sales",
            "consigned_stock",
            "settlements",
            "advances",
            "income_expense",
            "payroll_expense",
        ]
        self.assertEqual(ids, expected_ids)
        self.assertEqual(len(pairs), 8)

        self.assertEqual(
            label_fn(account_purpose, "consigned_stock"),
            "Запаси, передані на комісію",
        )
        self.assertEqual(label_fn(account_purpose, "stock"), "Запаси")
        self.assertEqual(label_fn(account_purpose, "revenue"), "Дохід від реалізації")
        self.assertEqual(label_fn(account_purpose, "cost_of_sales"), "Собівартість реалізації")
        self.assertEqual(label_fn(account_purpose, "settlements"), "Розрахунки з контрагентом")
        self.assertEqual(label_fn(account_purpose, "advances"), "Аванси за розрахунками")
        self.assertEqual(label_fn(account_purpose, "income_expense"), "Доходи і витрати за статтею")
        self.assertEqual(label_fn(account_purpose, "payroll_expense"), "Витрати на оплату праці")

        expected_pairs = [
            ("stock", "Запаси"),
            ("revenue", "Дохід від реалізації"),
            ("cost_of_sales", "Собівартість реалізації"),
            ("consigned_stock", "Запаси, передані на комісію"),
            ("settlements", "Розрахунки з контрагентом"),
            ("advances", "Аванси за розрахунками"),
            ("income_expense", "Доходи і витрати за статтею"),
            ("payroll_expense", "Витрати на оплату праці"),
        ]
        self._check_uk_translations(expected_pairs)

    def test_options_string(self):
        """test_options_string — options(ENTRY_SIDE) == "debit\\ncredit"."""
        options_fn = self._get_func("options")
        mod = self._require_enums()

        entry_side = self._get_enum("ENTRY_SIDE")
        self.assertEqual(options_fn(entry_side), "debit\ncredit")

        account_kind = self._get_enum("ACCOUNT_KIND")
        self.assertEqual(options_fn(account_kind), "active\npassive\nactive_passive")

        statement_form = self._get_enum("STATEMENT_FORM")
        self.assertEqual(options_fn(statement_form), "full\nsmall\nmicro")

        result_closing_period = self._get_enum("RESULT_CLOSING_PERIOD")
        self.assertEqual(options_fn(result_closing_period), "month\nquarter\nyear")

        closing_step = self._get_enum("CLOSING_STEP")
        self.assertEqual(
            options_fn(closing_step),
            "check\ncost_adjustment\nfx_revaluation\nproduction_costs\nclose_income_expense\nclose_result",
        )

        closing_step_state = self._get_enum("CLOSING_STEP_STATE")
        self.assertEqual(options_fn(closing_step_state), "pending\ndone\nwarning\nerror\nskipped")

        expense_element = self._get_enum("EXPENSE_ELEMENT")
        self.assertEqual(options_fn(expense_element), "materials\nlabour\nsocial\ndepreciation\nother")

        account_purpose = self._get_enum("ACCOUNT_PURPOSE")
        self.assertEqual(
            options_fn(account_purpose),
            "stock\nrevenue\ncost_of_sales\nconsigned_stock\nsettlements\nadvances\nincome_expense\npayroll_expense",
        )

        # Check that if options constants exist (e.g. ENTRY_SIDE_OPTIONS), they match options(enum)
        for name, enum_val in [
            ("ENTRY_SIDE", entry_side),
            ("ACCOUNT_KIND", account_kind),
            ("STATEMENT_FORM", statement_form),
            ("RESULT_CLOSING_PERIOD", result_closing_period),
            ("CLOSING_STEP", closing_step),
            ("CLOSING_STEP_STATE", closing_step_state),
            ("EXPENSE_ELEMENT", expense_element),
            ("ACCOUNT_PURPOSE", account_purpose),
        ]:
            opt_const_name = f"{name}_OPTIONS"
            if hasattr(mod, opt_const_name):
                self.assertEqual(getattr(mod, opt_const_name), options_fn(enum_val))
