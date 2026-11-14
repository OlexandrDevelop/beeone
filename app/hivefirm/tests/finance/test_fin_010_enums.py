# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import sys
import unittest

# Ensure HiveFirm repository root is in sys.path
_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    from hivefirm.finance import enums
except (ImportError, ModuleNotFoundError):
    enums = None


class TestFin010Enums(HiveFirmTestCase):
    """Червоні тести для FIN-010: Перерахування підсистеми «фінанси» — структура: 8 перерахувань у enums.py."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("hivefirm.finance.enums is not implemented yet")
        return enums

    def _get_enum(self, name: str):
        mod = self._require_enums()
        if hasattr(mod, name):
            return getattr(mod, name)
        if hasattr(mod, name.lower()):
            return getattr(mod, name.lower())
        if hasattr(mod, name.upper()):
            return getattr(mod, name.upper())
        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            if name in mod.ENUMS:
                return mod.ENUMS[name]
            if name.lower() in mod.ENUMS:
                return mod.ENUMS[name.lower()]
            if name.upper() in mod.ENUMS:
                return mod.ENUMS[name.upper()]
        raise NotImplementedError(f"Enum '{name}' is not defined in hivefirm.finance.enums")

    def _extract_pairs(self, enum_obj) -> list[tuple[str, str]]:
        if isinstance(enum_obj, (tuple, list)):
            pairs = []
            for item in enum_obj:
                if isinstance(item, (tuple, list)) and len(item) >= 2:
                    pairs.append((str(item[0]), str(item[1])))
                else:
                    pairs.append((str(item), str(item)))
            return pairs
        if isinstance(enum_obj, dict):
            return [(str(k), str(v)) for k, v in enum_obj.items()]
        raise TypeError(f"Unsupported enum structure type: {type(enum_obj)}")

    def _get_label(self, enum_obj, ident: str) -> str:
        mod = self._require_enums()
        if hasattr(mod, "label") and callable(getattr(mod, "label")):
            try:
                return getattr(mod, "label")(enum_obj, ident)
            except Exception:
                pass
        pairs = self._extract_pairs(enum_obj)
        for k, v in pairs:
            if k == ident:
                return v
        raise KeyError(f"Identifier '{ident}' not found in enum")

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок, апострофів та нерозривних пробілів."""
        return (
            s.replace("«", "")
            .replace("»", "")
            .replace("“", "")
            .replace("”", "")
            .replace("„", "")
            .replace("ʼ", "'")
            .replace("’", "'")
            .replace("`", "'")
            .replace("\u00a0", " ")
            .strip()
        )

    # -------------------------------------------------------------------------
    # 12 обов'язкових тестів за специфікацією FIN-010
    # -------------------------------------------------------------------------

    def test_item_kind_values(self):
        """test_item_kind_values — рівно income, expense; підписи «Доходи», «Витрати»."""
        item_kind = self._get_enum("ITEM_KIND")
        pairs = self._extract_pairs(item_kind)
        ids = [p[0] for p in pairs]
        self.assertEqual(
            ids,
            ["income", "expense"],
            f"ITEM_KIND must contain exactly income, expense in order, got {ids}",
        )
        self.assertEqual(len(pairs), 2)
        self.assertEqual(
            self._normalize(self._get_label(item_kind, "income")),
            self._normalize("Доходи"),
        )
        self.assertEqual(
            self._normalize(self._get_label(item_kind, "expense")),
            self._normalize("Витрати"),
        )

    def test_expense_class_values_and_service(self):
        """test_expense_class_values_and_service — 5 значень у порядку direct, indirect, cost_of_goods, exchange_difference, other; SERVICE_EXPENSE_CLASSES == {"cost_of_goods", "exchange_difference"}."""
        expense_class = self._get_enum("EXPENSE_CLASS")
        pairs = self._extract_pairs(expense_class)
        ids = [p[0] for p in pairs]
        expected_ids = ["direct", "indirect", "cost_of_goods", "exchange_difference", "other"]
        self.assertEqual(
            ids,
            expected_ids,
            f"EXPENSE_CLASS must contain {expected_ids} in order, got {ids}",
        )
        self.assertEqual(len(pairs), 5)

        expected_labels = {
            "direct": "Прямі",
            "indirect": "Непрямі",
            "cost_of_goods": "Собівартість",
            "exchange_difference": "Курсові різниці",
            "other": "Інші",
        }
        for ident, lbl in expected_labels.items():
            self.assertEqual(
                self._normalize(self._get_label(expense_class, ident)),
                self._normalize(lbl),
                f"Label mismatch for '{ident}' in EXPENSE_CLASS",
            )

        mod = self._require_enums()
        if not hasattr(mod, "SERVICE_EXPENSE_CLASSES"):
            raise NotImplementedError(
                "SERVICE_EXPENSE_CLASSES is not defined in hivefirm.finance.enums"
            )
        service_classes = getattr(mod, "SERVICE_EXPENSE_CLASSES")
        self.assertEqual(
            set(service_classes),
            {"cost_of_goods", "exchange_difference"},
            f"SERVICE_EXPENSE_CLASSES must be {{'cost_of_goods', 'exchange_difference'}}, got {service_classes}",
        )

    def test_distribution_method_closed_list(self):
        """test_distribution_method_closed_list — рівно 5 значень; значень by_quantity і manual немає."""
        dist_method = self._get_enum("DISTRIBUTION_METHOD")
        pairs = self._extract_pairs(dist_method)
        ids = [p[0] for p in pairs]
        expected_ids = [
            "none",
            "by_revenue",
            "by_gross_profit",
            "by_direct_costs",
            "by_cost_of_goods",
        ]
        self.assertEqual(
            ids,
            expected_ids,
            f"DISTRIBUTION_METHOD must contain {expected_ids} in order, got {ids}",
        )
        self.assertEqual(len(pairs), 5)
        self.assertNotIn("by_quantity", ids, "DISTRIBUTION_METHOD must not contain 'by_quantity'")
        self.assertNotIn("manual", ids, "DISTRIBUTION_METHOD must not contain 'manual'")

    def test_distribution_method_labels(self):
        """test_distribution_method_labels — by_cost_of_goods має підпис «За собівартістю реалізації»."""
        enum_obj = self._get_enum("DISTRIBUTION_METHOD")
        pairs = self._extract_pairs(enum_obj)
        pair_dict = dict(pairs)

        self.assertIn("by_cost_of_goods", pair_dict)
        self.assertEqual(
            self._normalize(pair_dict["by_cost_of_goods"]),
            self._normalize("За собівартістю реалізації"),
        )
        self.assertEqual(
            self._normalize(self._get_label(enum_obj, "by_cost_of_goods")),
            self._normalize("За собівартістю реалізації"),
        )

        expected = [
            ("none", "Не розподіляти"),
            ("by_revenue", "За виручкою"),
            ("by_gross_profit", "За валовим прибутком"),
            ("by_direct_costs", "За прямими витратами"),
            ("by_cost_of_goods", "За собівартістю реалізації"),
        ]
        for ident, expected_lbl in expected:
            self.assertIn(ident, pair_dict)
            self.assertEqual(
                self._normalize(pair_dict[ident]),
                self._normalize(expected_lbl),
                f"Label mismatch for '{ident}' in DISTRIBUTION_METHOD",
            )

        # Перевірка наявності та контексту перекладів у uk.csv
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "finance"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError("Translations file hivefirm/finance/translations/uk.csv not found")

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and r[0].strip():
                    rows.append(r)

        if not rows:
            raise NotImplementedError("Translations file hivefirm/finance/translations/uk.csv is empty")

        for r in rows:
            self.assertGreaterEqual(
                len(r),
                3,
                f"Row {r} in uk.csv must have at least 3 columns (key, translation, context)",
            )
            context = r[2].strip()
            self.assertTrue(
                context.startswith("finance"),
                f"Context for row {r} must be or start with 'finance', got '{context}'",
            )

        trans_dict = {r[0].strip(): r[1].strip() for r in rows}
        self.assertIn("by_cost_of_goods", trans_dict)
        self.assertEqual(
            self._normalize(trans_dict["by_cost_of_goods"]),
            self._normalize("За собівартістю реалізації"),
        )

    def test_result_group_values(self):
        """test_result_group_values — 6 значень; allocated_expense — «Розподілені непрямі витрати»."""
        res_group = self._get_enum("RESULT_GROUP")
        pairs = self._extract_pairs(res_group)
        ids = [p[0] for p in pairs]
        expected_ids = [
            "income",
            "cost_of_goods",
            "direct_expense",
            "allocated_expense",
            "exchange_difference",
            "other",
        ]
        self.assertEqual(
            ids,
            expected_ids,
            f"RESULT_GROUP must contain {expected_ids} in order, got {ids}",
        )
        self.assertEqual(len(pairs), 6)

        expected_labels = {
            "income": "Доходи",
            "cost_of_goods": "Собівартість реалізації",
            "direct_expense": "Прямі витрати",
            "allocated_expense": "Розподілені непрямі витрати",
            "exchange_difference": "Курсові різниці",
            "other": "Інші доходи і витрати",
        }
        for ident, lbl in expected_labels.items():
            self.assertEqual(
                self._normalize(self._get_label(res_group, ident)),
                self._normalize(lbl),
                f"Label mismatch for '{ident}' in RESULT_GROUP",
            )

    def test_account_type_values(self):
        """test_account_type_values — 4 значення; active_passive — «Активно-пасивний»."""
        acc_type = self._get_enum("ACCOUNT_TYPE")
        pairs = self._extract_pairs(acc_type)
        ids = [p[0] for p in pairs]
        expected_ids = ["active", "passive", "active_passive", "result"]
        self.assertEqual(
            ids,
            expected_ids,
            f"ACCOUNT_TYPE must contain {expected_ids} in order, got {ids}",
        )
        self.assertEqual(len(pairs), 4)

        expected_labels = {
            "active": "Активний",
            "passive": "Пасивний",
            "active_passive": "Активно-пасивний",
            "result": "Результатний",
        }
        for ident, lbl in expected_labels.items():
            self.assertEqual(
                self._normalize(self._get_label(acc_type, ident)),
                self._normalize(lbl),
                f"Label mismatch for '{ident}' in ACCOUNT_TYPE",
            )

    def test_closing_step_order(self):
        """test_closing_step_order — STEP_ORDER = check, cost, exchange_differences, depreciation, distribution, financial_result, lock."""
        closing_step = self._get_enum("CLOSING_STEP")
        pairs = self._extract_pairs(closing_step)
        ids = [p[0] for p in pairs]
        expected_order = [
            "check",
            "cost",
            "exchange_differences",
            "depreciation",
            "distribution",
            "financial_result",
            "lock",
        ]
        self.assertEqual(
            ids,
            expected_order,
            f"CLOSING_STEP must contain {expected_order} in order, got {ids}",
        )
        self.assertEqual(len(pairs), 7)

        expected_labels = {
            "check": "Перевірка перед закриттям",
            "cost": "Собівартість",
            "exchange_differences": "Курсові різниці",
            "depreciation": "Амортизація майна",
            "distribution": "Розподіл витрат",
            "financial_result": "Фінансовий результат",
            "lock": "Блокування періоду",
        }
        for ident, lbl in expected_labels.items():
            self.assertEqual(
                self._normalize(self._get_label(closing_step, ident)),
                self._normalize(lbl),
                f"Label mismatch for '{ident}' in CLOSING_STEP",
            )

        mod = self._require_enums()
        if not hasattr(mod, "STEP_ORDER"):
            raise NotImplementedError("STEP_ORDER is not defined in hivefirm.finance.enums")
        step_order = getattr(mod, "STEP_ORDER")
        self.assertEqual(
            list(step_order),
            expected_order,
            f"STEP_ORDER must be {expected_order}, got {step_order}",
        )

    def test_closing_state_values(self):
        """test_closing_state_values — not_started, in_progress, closed, outdated."""
        closing_state = self._get_enum("CLOSING_STATE")
        pairs = self._extract_pairs(closing_state)
        ids = [p[0] for p in pairs]
        expected_ids = ["not_started", "in_progress", "closed", "outdated"]
        self.assertEqual(
            ids,
            expected_ids,
            f"CLOSING_STATE must contain {expected_ids} in order, got {ids}",
        )
        self.assertEqual(len(pairs), 4)

        expected_labels = {
            "not_started": "Не виконувалось",
            "in_progress": "Виконується",
            "closed": "Закрито",
            "outdated": "Потребує повторного виконання",
        }
        for ident, lbl in expected_labels.items():
            self.assertEqual(
                self._normalize(self._get_label(closing_state, ident)),
                self._normalize(lbl),
                f"Label mismatch for '{ident}' in CLOSING_STATE",
            )

    def test_step_state_values(self):
        """test_step_state_values — pending, done, failed, skipped; skipped — «Вимкнено»."""
        step_state = self._get_enum("STEP_STATE")
        pairs = self._extract_pairs(step_state)
        ids = [p[0] for p in pairs]
        expected_ids = ["pending", "done", "failed", "skipped"]
        self.assertEqual(
            ids,
            expected_ids,
            f"STEP_STATE must contain {expected_ids} in order, got {ids}",
        )
        self.assertEqual(len(pairs), 4)

        expected_labels = {
            "pending": "Не виконано",
            "done": "Виконано",
            "failed": "Помилка",
            "skipped": "Вимкнено",
        }
        for ident, lbl in expected_labels.items():
            self.assertEqual(
                self._normalize(self._get_label(step_state, ident)),
                self._normalize(lbl),
                f"Label mismatch for '{ident}' in STEP_STATE",
            )

    def test_result_group_of(self):
        """test_result_group_of — (expense, direct) → direct_expense; (expense, indirect, allocated=True) → allocated_expense; (expense, indirect) → direct_expense; (income, None) → income; (expense, exchange_difference) → exchange_difference; (expense, other) → other; (expense, cost_of_goods) → cost_of_goods."""
        mod = self._require_enums()
        if not hasattr(mod, "result_group_of") or not callable(getattr(mod, "result_group_of")):
            raise NotImplementedError(
                "Function 'result_group_of' is not defined in hivefirm.finance.enums"
            )
        result_group_of = getattr(mod, "result_group_of")

        # (expense, direct) → direct_expense
        self.assertEqual(result_group_of("expense", "direct"), "direct_expense")

        # (expense, indirect, allocated=True) → allocated_expense
        self.assertEqual(
            result_group_of("expense", "indirect", allocated=True),
            "allocated_expense",
        )

        # (expense, indirect) → direct_expense (allocated defaults to False)
        self.assertEqual(result_group_of("expense", "indirect"), "direct_expense")
        self.assertEqual(
            result_group_of("expense", "indirect", allocated=False),
            "direct_expense",
        )

        # (income, None) → income
        self.assertEqual(result_group_of("income", None), "income")
        self.assertEqual(result_group_of("income"), "income")

        # (expense, exchange_difference) → exchange_difference
        self.assertEqual(
            result_group_of("expense", "exchange_difference"),
            "exchange_difference",
        )

        # (expense, other) → other
        self.assertEqual(result_group_of("expense", "other"), "other")

        # (expense, cost_of_goods) → cost_of_goods
        self.assertEqual(result_group_of("expense", "cost_of_goods"), "cost_of_goods")

    def test_result_group_of_exchange_gain(self):
        """test_result_group_of_exchange_gain — (income, None, predefined_id="exchange_gain") → exchange_difference; (income, None, predefined_id="sales_revenue") → income."""
        mod = self._require_enums()
        if not hasattr(mod, "result_group_of") or not callable(getattr(mod, "result_group_of")):
            raise NotImplementedError(
                "Function 'result_group_of' is not defined in hivefirm.finance.enums"
            )
        result_group_of = getattr(mod, "result_group_of")

        # (income, None, predefined_id="exchange_gain") → exchange_difference
        self.assertEqual(
            result_group_of("income", None, predefined_id="exchange_gain"),
            "exchange_difference",
        )
        self.assertEqual(
            result_group_of("income", predefined_id="exchange_gain"),
            "exchange_difference",
        )

        # (income, None, predefined_id="sales_revenue") → income
        self.assertEqual(
            result_group_of("income", None, predefined_id="sales_revenue"),
            "income",
        )
        self.assertEqual(
            result_group_of("income", predefined_id="sales_revenue"),
            "income",
        )

    def test_options_string(self):
        """test_options_string — options(ITEM_KIND) = «income\\nexpense»."""
        mod = self._require_enums()
        if not hasattr(mod, "options") or not callable(getattr(mod, "options")):
            raise NotImplementedError(
                "Function 'options' is not defined in hivefirm.finance.enums"
            )
        options_fn = getattr(mod, "options")

        item_kind = self._get_enum("ITEM_KIND")
        self.assertEqual(options_fn(item_kind), "income\nexpense")

        expense_class = self._get_enum("EXPENSE_CLASS")
        self.assertEqual(
            options_fn(expense_class),
            "direct\nindirect\ncost_of_goods\nexchange_difference\nother",
        )

        distribution_method = self._get_enum("DISTRIBUTION_METHOD")
        self.assertEqual(
            options_fn(distribution_method),
            "none\nby_revenue\nby_gross_profit\nby_direct_costs\nby_cost_of_goods",
        )

        result_group = self._get_enum("RESULT_GROUP")
        self.assertEqual(
            options_fn(result_group),
            "income\ncost_of_goods\ndirect_expense\nallocated_expense\nexchange_difference\nother",
        )

        account_type = self._get_enum("ACCOUNT_TYPE")
        self.assertEqual(
            options_fn(account_type),
            "active\npassive\nactive_passive\nresult",
        )

        closing_step = self._get_enum("CLOSING_STEP")
        self.assertEqual(
            options_fn(closing_step),
            "check\ncost\nexchange_differences\ndepreciation\ndistribution\nfinancial_result\nlock",
        )

        closing_state = self._get_enum("CLOSING_STATE")
        self.assertEqual(
            options_fn(closing_state),
            "not_started\nin_progress\nclosed\noutdated",
        )

        step_state = self._get_enum("STEP_STATE")
        self.assertEqual(
            options_fn(step_state),
            "pending\ndone\nfailed\nskipped",
        )

        # Finance DESK is a mapping; dependent tasks may register entries here.
        try:
            from hivefirm.finance import platform as fin_platform
        except (ImportError, ModuleNotFoundError):
            fin_platform = None

        if fin_platform is None or not hasattr(fin_platform, "DESK"):
            raise NotImplementedError("hivefirm.finance.platform.DESK is not defined")
        self.assertIsInstance(
            fin_platform.DESK,
            dict,
            "DESK in hivefirm/finance/platform.py must be a mapping",
        )


if __name__ == "__main__":
    unittest.main()
