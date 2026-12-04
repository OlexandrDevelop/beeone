"""T-2611: bold is taken away only in the reports of beeone_app/ledger/report (user 2026-11-27, T-2579); the other
reports that stack their resources with beeone_app.ledger.report.structure keep their bold totals."""

import ast
import os
import unittest
from unittest.mock import patch

import frappe

from beeone_app.finance.report.management_balance_sheet import layout, management_balance_sheet
from beeone_app.ledger.report import structure
from beeone_app.tax_reporting.report.budget_settlements_report import budget_settlements_report

APP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LEDGER_REPORTS = os.path.join(APP, "ledger", "report")


def stack_calls():
    """(path, bold keyword or None) of every call of structure.stack in the app."""
    out = []
    for root, _dirs, files in os.walk(APP):
        for name in files:
            if not name.endswith(".py") or name.startswith("test_"):
                continue
            path = os.path.join(root, name)
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read(), path)
            for node in ast.walk(tree):
                func = getattr(node, "func", None)
                if (
                    isinstance(node, ast.Call)
                    and isinstance(func, ast.Attribute)
                    and func.attr == "stack"
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "structure"
                ):
                    bold = next((kw.value for kw in node.keywords if kw.arg == "bold"), None)
                    out.append((path, None if bold is None else ast.literal_eval(bold)))
    return out


class TestBoldOnlyOutsideLedgerReports(unittest.TestCase):
    def test_stack_keeps_bold_by_default(self):
        rows = [{"label": "Σ", "bold": 1, "indent": 0}]
        with patch.object(structure, "apply_layout", return_value=([], rows)):
            _columns, result = structure.stack([], rows, {}, {})
        self.assertEqual(result[0]["bold"], 1)

    def test_ledger_reports_and_only_they_drop_bold(self):
        calls = stack_calls()
        ledger = [(path, bold) for path, bold in calls if path.startswith(LEDGER_REPORTS + os.sep)]
        other = [(path, bold) for path, bold in calls if not path.startswith(LEDGER_REPORTS + os.sep)]
        self.assertTrue(ledger)
        self.assertTrue(other)
        self.assertEqual([path for path, bold in ledger if bold is not False], [])
        self.assertEqual([path for path, bold in other if bold is False], [])


class TestNonLedgerReportsKeepBoldTotals(unittest.TestCase):
    def setUp(self):
        frappe.set_user("Administrator")

    def test_management_balance_sheet(self):
        rows = [
            layout._row("Актив", 100, 0, "Актив", bold=1),
            layout._row("10 Гроші", 100, 1, "Актив", account="10"),
            layout._row("Актив − Пасив", 0, 0, None, bold=1, control=1),
        ]
        with (
            patch.object(structure, "settings_of", return_value=dict(structure.NO_SETTINGS)),
            patch.object(layout, "build_rows", return_value=rows),
        ):
            result = management_balance_sheet.execute({"as_of_date": "2026-11-29"})
        data = result[1]
        self.assertEqual([row.get("bold") for row in data], [1, 0, 1])

    def test_budget_settlements_report(self):
        row = {"tax": "ПДФО", "opening": 10.0, "accrued": 5.0, "paid": 3.0, "other": 0.0, "closing": 12.0}
        data = [row, budget_settlements_report.total_row([row])]
        with (
            patch.object(structure, "settings_of", return_value=dict(structure.NO_SETTINGS)),
            patch.object(budget_settlements_report, "get_data", return_value=data),
        ):
            _columns, result = budget_settlements_report.execute(
                {"organization": "T-2611", "date_from": "2026-01-01", "date_to": "2026-11-29"}
            )
        self.assertNotIn("bold", result[0])
        self.assertEqual(result[-1]["bold"], 1)
        self.assertEqual(result[-1]["closing"], 12.0)


if __name__ == "__main__":
    unittest.main()
