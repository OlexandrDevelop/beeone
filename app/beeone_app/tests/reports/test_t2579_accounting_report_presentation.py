"""T-2579: accounting report rows keep hierarchy but never carry bold styling."""

from unittest.mock import patch
import unittest

from beeone_app.ledger.report import structure


class TestAccountingReportPresentation(unittest.TestCase):
    def test_ledger_stack_removes_bold_without_removing_hierarchy(self):
        rows = [{"group": "10", "bold": 1, "indent": 0, "is_group": 1}, {"group": "101", "indent": 1}]
        with patch.object(structure, "apply_layout", return_value=([], rows)):
            _columns, result = structure.stack([], rows, {}, {}, bold=False)

        self.assertEqual(result[0]["indent"], 0)
        self.assertEqual(result[0]["is_group"], 1)
        self.assertNotIn("bold", result[0])
        self.assertNotIn("bold", result[1])


if __name__ == "__main__":
    unittest.main()
