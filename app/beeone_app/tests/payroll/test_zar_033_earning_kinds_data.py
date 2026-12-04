# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Predefined Earning Deduction Kinds and the 2026 rates (ZAR-033), docs/зарплата/види-нарахувань-і-утримань.md
(sections «Структура › Предвизначені елементи», «Алгоритми» (початкові rates на 2026), «Поведінка полів»).

Acceptance criteria:
- AC1: ZAR-033 реалізовано відповідно до docs.
- AC2: Усі тести цього файлу проходять (кожен ≤ 20 с), і повторно на тому ж стеку.

Decisions where the task text leaves room (the team builds on them):
- D1 the setup entry point is ``beeone_app.payroll.setup.earning_kinds.ensure_predefined_kinds()`` (the project name
  pattern of ``ensure_predefined_states``); it is idempotent and is called from ``after_migrate`` (hooks.py).
  Every test calls it first, so the data does not depend on the state of the shared stack.
- D2 the predefined records come from main: Income Expense Items by ``predefined_id`` («payroll»,
  «social_contributions», FIN-530) and Tax Kind records named by code («pit», «military_levy», «ssc», BUH-023).
- D3 a repeated run never overwrites an edited title or edited rates; a missing kind is created again with the
  predefined attributes (also when the options «Відрядні наряди» / «Облік робочого часу» are off).
- D4 rates are read through ``beeone_app.payroll.rates.rate_for_month`` (ZAR-032).
  T-2546 adds historical rates; T-2599 verifies the corrected 2025/2026 SSC bases.
- D5 the docs say «Бухгалтер»; the accountant role of the project is «Бухгалтер-обліковець».
- D6 the tests do not assert the content of uk.csv (the titles are stored in Ukrainian in the records); en.csv holds
  rows «<український заголовок>,<English>» for the 10 titles.

Deferred without stubs: the rate in payroll calculation (ZAR-044…ZAR-049); the reporting tax-parameter register
(out of scope of the task).
"""

import csv
import importlib
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import frappe

from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Earning Deduction Kind"

# code: (title, class, method, calc_order)
EXPECTED = {
    "salary": ("Оклад", "accrual", "salary", 10),
    "hourly_pay": ("Погодинна оплата", "accrual", "hourly", 10),
    "piecework_pay": ("Відрядна оплата", "accrual", "piecework", 10),
    "sales_bonus": ("Відсоток з продажів", "accrual", "sales_percent", 10),
    "bonus": ("Премія", "accrual", "manual", 10),
    "vacation_pay": ("Відпускні", "accrual", "manual", 10),
    "sick_pay": ("Лікарняні", "accrual", "manual", 10),
    "pit": ("ПДФО", "deduction", "pit", 80),
    "military_levy": ("Військовий збір", "deduction", "military_levy", 80),
    "ssc": ("ЄСВ роботодавця", "employer_contribution", "ssc", 100),
}
ACCRUALS = [code for code, row in EXPECTED.items() if row[1] == "accrual"]
TAX_OF = {"pit": "pit", "military_levy": "military_levy", "ssc": "ssc"}
EN_TITLES = {
    "Оклад": "Salary",
    "Погодинна оплата": "Hourly pay",
    "Відрядна оплата": "Piecework pay",
    "Відсоток з продажів": "Sales percent",
    "Премія": "Bonus",
    "Відпускні": "Vacation pay",
    "Лікарняні": "Sick pay",
    "ПДФО": "PIT",
    "Військовий збір": "Military levy",
    "ЄСВ роботодавця": "SSC",
}


def _ensure():
    try:
        mod = importlib.import_module("beeone_app.payroll.setup.earning_kinds")
    except ImportError:
        mod = None
    fn = getattr(mod, "ensure_predefined_kinds", None)
    assert callable(fn), "beeone_app.payroll.setup.earning_kinds.ensure_predefined_kinds is not implemented"
    return fn()


def _kind(code):
    return frappe.get_doc(DOCTYPE, code)


def _item(predefined_id):
    return frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id}, "name")


def _rates():
    from beeone_app.payroll import rates

    return rates


class TestZar033EarningKindsData(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        # a commit inside a test would keep its deletions of the predefined kinds for the next test files
        commit = patch.object(frappe.db, "commit")
        self.commit = commit.start()
        self.addCleanup(commit.stop)
        _ensure()

    # ------------------------------------------------------------------ set
    def test_ten_predefined_kinds_exist(self):
        codes = frappe.get_all(DOCTYPE, filters={"code": ("in", list(EXPECTED))}, pluck="code")
        self.assertEqual(sorted(codes), sorted(EXPECTED))
        self.assertEqual(len(EXPECTED), 10)

    def test_classes_and_methods(self):
        for code, (_title, earning_class, method, _order) in EXPECTED.items():
            kind = _kind(code)
            self.assertEqual(kind.earning_class, earning_class, code)
            self.assertEqual(kind.calc_method, method, code)

    def test_calc_order_values(self):
        orders = [int(_kind(code).calc_order) for code in EXPECTED]
        self.assertEqual(orders, [10, 10, 10, 10, 10, 10, 10, 80, 80, 100])

    def test_accrual_flags(self):
        self.assertIn("sick_pay", ACCRUALS)
        self.assertEqual(len(ACCRUALS), 7)
        for code in ACCRUALS:
            kind = _kind(code)
            self.assertEqual((kind.is_taxable, kind.in_ssc_base), (1, 1), code)
        for code in ("pit", "military_levy", "ssc"):
            kind = _kind(code)
            self.assertEqual((kind.is_taxable, kind.in_ssc_base), (0, 0), code)

    def test_expense_items(self):
        payroll, social = _item("payroll"), _item("social_contributions")
        self.assertTrue(payroll and social, "predefined items payroll / social_contributions (FIN-530) are missing")
        self.assertEqual(frappe.db.get_value("Income Expense Item", payroll, "title"), "Оплата праці")
        self.assertEqual(
            frappe.db.get_value("Income Expense Item", social, "title"), "Відрахування на соціальні заходи"
        )
        for code in ACCRUALS:
            self.assertEqual(_kind(code).income_expense_item, payroll, code)
        self.assertEqual(_kind("ssc").income_expense_item, social)
        for code in ("pit", "military_levy"):
            self.assertFalse(_kind(code).income_expense_item, code)

    def test_tax_links(self):
        for code, tax in TAX_OF.items():
            self.assertEqual(_kind(code).tax, tax, code)
            self.assertTrue(frappe.db.exists("Tax Kind", tax), tax)
        self.assertEqual(frappe.db.get_value("Tax Kind", "pit", "tax_name"), "Податок на доходи фізичних осіб")
        self.assertEqual(frappe.db.get_value("Tax Kind", "military_levy", "tax_name"), "Військовий збір")
        self.assertEqual(frappe.db.get_value("Tax Kind", "ssc", "tax_name"), "Єдиний соціальний внесок")
        for code in ACCRUALS:
            self.assertFalse(_kind(code).tax, code)

    def test_predefined_flag_set(self):
        for code in EXPECTED:
            self.assertEqual(_kind(code).is_predefined, 1, code)
        self.assertFalse(_kind("salary").deletion_mark)

    # ---------------------------------------------------------------- rates
    def test_rates_2026_pit(self):
        result = _rates().rate_for_month("pit", 2026, 3)
        self.assertEqual(result["rate"], Decimal("18"))
        self.assertEqual(str(result["valid_from"]), "2026-01-01")
        self.assertIsNone(result["min_base"])
        self.assertIsNone(result["max_base"])
        self.assertEqual(len(_kind("pit").rates), 2)

    def test_rates_2026_military(self):
        result = _rates().rate_for_month("military_levy", 2026, 3)
        self.assertEqual(result["rate"], Decimal("5"))
        self.assertEqual(str(result["valid_from"]), "2026-01-01")
        self.assertEqual(len(_kind("military_levy").rates), 3)

    def test_rates_2026_ssc_with_bases(self):
        for month in (1, 3, 12):
            result = _rates().rate_for_month("ssc", 2026, month)
            self.assertEqual(result["rate"], Decimal("22"))
            self.assertEqual(result["min_base"], Decimal("8647"))
            self.assertEqual(result["max_base"], Decimal("172940"))
        self.assertEqual(Decimal("172940"), 20 * Decimal("8647"))
        self.assertEqual(len(_kind("ssc").rates), 2)

    def test_historical_rates_2025(self):
        for code, expected in (("pit", 18), ("military_levy", 5), ("ssc", 22)):
            self.assertEqual(_rates().rate_for_month(code, 2025, 12)["rate"], Decimal(expected))
        self.assertEqual(_rates().rate_for_month("ssc", 2025, 12)["max_base"], Decimal(160000))
        with self.assertRaises(frappe.ValidationError):
            _rates().rate_for_month("ssc", 2024, 12)

    def test_approved_historical_rate_rows(self):
        # Team Lead T-2598 approval; SSC history: docs/зарплата/види-нарахувань-і-утримань.md, T-2599.
        expected = {
            "pit": [("2015-01-01", 18), ("2026-01-01", 18)],
            "military_levy": [("2014-08-03", 1.5), ("2024-12-01", 5), ("2026-01-01", 5)],
            "ssc": [("2025-01-01", 22), ("2026-01-01", 22)],
        }
        for code, rows in expected.items():
            with self.subTest(code=code):
                self.assertEqual([(str(r.valid_from), float(r.rate_percent)) for r in _kind(code).rates], rows)
        self.assertEqual(_rates().rate_for_month("pit", 2015, 1)["rate"], Decimal(18))
        self.assertEqual(_rates().rate_for_month("military_levy", 2024, 11)["rate"], Decimal("1.5"))
        self.assertEqual(_rates().rate_for_month("military_levy", 2024, 12)["rate"], Decimal(5))
        self.assertEqual(_rates().rate_for_month("ssc", 2025, 1)["min_base"], Decimal(8000))

    def test_accruals_have_no_rates(self):
        for code in ACCRUALS:
            self.assertEqual(len(_kind(code).rates), 0, code)

    # ------------------------------------------------------------ idempotent
    def test_setup_idempotent_keeps_edited_title_and_rates(self):
        bonus = _kind("bonus")
        bonus.title = "Бонус"
        bonus.save(ignore_permissions=True)
        pit = _kind("pit")
        next(r for r in pit.rates if str(r.valid_from) == "2026-01-01").rate_percent = 19
        pit.append("rates", {"valid_from": "2027-01-01", "rate_percent": 20})
        pit.save(ignore_permissions=True)

        _ensure()
        _ensure()

        self.assertEqual(frappe.db.get_value(DOCTYPE, "bonus", "title"), "Бонус")
        self.assertEqual(frappe.db.count(DOCTYPE, {"code": ("in", list(EXPECTED))}), 10)
        pit = _kind("pit")
        self.assertEqual([(str(r.valid_from), float(r.rate_percent)) for r in pit.rates],
                         [("2015-01-01", 18.0), ("2026-01-01", 19.0), ("2027-01-01", 20.0)])
        self.assertEqual(_rates().rate_for_month("pit", 2026, 3)["rate"], Decimal("19"))
        self.assertEqual(len(_kind("ssc").rates), 2)

    def test_setup_recreates_missing_kinds(self):
        frappe.db.delete("Earning Deduction Rate", {"parenttype": DOCTYPE, "parent": ("in", list(EXPECTED))})
        frappe.db.delete("Earning Deduction Base", {"parenttype": DOCTYPE, "parent": ("in", list(EXPECTED))})
        frappe.db.delete(DOCTYPE, {"code": ("in", list(EXPECTED))})
        self.assertEqual(frappe.db.count(DOCTYPE, {"code": ("in", list(EXPECTED))}), 0)

        _ensure()

        for code, (title, earning_class, method, order) in EXPECTED.items():
            kind = _kind(code)
            self.assertEqual(
                (kind.title, kind.earning_class, kind.calc_method, int(kind.calc_order), kind.is_predefined),
                (title, earning_class, method, order, 1),
                code,
            )
        self.assertEqual(_rates().rate_for_month("ssc", 2026, 5)["max_base"], Decimal("172940"))
        self.assertEqual(_kind("pit").tax, "pit")
        self.assertEqual(_kind("salary").income_expense_item, _item("payroll"))

    def test_setup_does_not_commit(self):
        # the runtime setup leaves the transaction to its caller (patch, migrate, test): T-2626
        from beeone_app.finance.patches.create_predefined_items import ensure_predefined_items

        frappe.db.delete("Earning Deduction Rate", {"parenttype": DOCTYPE, "parent": "salary"})
        frappe.db.delete(DOCTYPE, {"code": "salary"})
        self.commit.reset_mock()

        ensure_predefined_items()
        _ensure()

        self.commit.assert_not_called()
        self.assertTrue(frappe.db.exists(DOCTYPE, "salary"))

    # ------------------------------------------------------------- protection
    def test_predefined_cannot_be_deleted(self):
        for code in EXPECTED:
            with self.assertRaises(frappe.ValidationError) as ctx:
                frappe.delete_doc(DOCTYPE, code, ignore_permissions=True)
            self.assertIn("Предвизначений вид не можна видаляти", str(ctx.exception))
            self.assertTrue(frappe.db.exists(DOCTYPE, code), code)

    def test_predefined_cannot_be_deleted_by_accountant(self):
        with self.as_user(["Бухгалтер-обліковець"]):
            with self.assertRaises((frappe.ValidationError, frappe.PermissionError)):
                frappe.delete_doc(DOCTYPE, "salary")
        self.assertTrue(frappe.db.exists(DOCTYPE, "salary"))

    def test_predefined_code_class_method_are_locked(self):
        kind = _kind("salary")
        kind.calc_method = "manual"
        with self.assertRaises(frappe.ValidationError):
            kind.save(ignore_permissions=True)
        kind = _kind("sick_pay")
        kind.earning_class = "deduction"
        with self.assertRaises(frappe.ValidationError):
            kind.save(ignore_permissions=True)
        kind = _kind("bonus")
        kind.deletion_mark = 1
        with self.assertRaises(frappe.ValidationError):
            kind.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value(DOCTYPE, "salary", "calc_method"), "salary")

    # ----------------------------------------------------------- translations
    def test_uk_titles(self):
        for code, (title, *_rest) in EXPECTED.items():
            self.assertEqual(frappe.db.get_value(DOCTYPE, code, "title"), title, code)

    def test_en_titles(self):
        path = Path(__file__).resolve().parent.parent.parent / "payroll" / "translations" / "en.csv"
        self.assertTrue(path.is_file(), f"{path} must exist")
        with path.open(encoding="utf-8") as f:
            rows = {row[0].strip(): row[1].strip() for row in csv.reader(f) if len(row) >= 2 and any(row)}
        for uk_title, en_title in EN_TITLES.items():
            self.assertEqual(rows.get(uk_title), en_title, uk_title)
