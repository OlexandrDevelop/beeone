"""T-2599: statutory seed and in-place correction on populated PostgreSQL."""

from decimal import Decimal
from unittest.mock import patch

import frappe

from beeone_app.payroll.rates import rate_for_month
from beeone_app.payroll.setup.earning_kinds import PREDEFINED, ensure_predefined_kinds
from beeone_app.patches.t2599_ssc_max_base import execute
from beeone_app.tests.base import HiveFirmTestCase


class TestSscHistory(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        ensure_predefined_kinds()
        frappe.db.delete("Earning Deduction Rate", {"parent": "ssc", "parenttype": "Earning Deduction Kind"})
        self.rows = []
        for day, minimum, maximum in (("2025-01-01", 8000, 120000), ("2026-01-01", 8647, 129705)):
            self.rows.append(frappe.get_doc(dict(
                doctype="Earning Deduction Rate", parent="ssc", parenttype="Earning Deduction Kind",
                parentfield="rates", valid_from=day, rate_percent=22, min_base=minimum, max_base=maximum,
            )).insert(ignore_permissions=True))

    def snapshot(self):
        return frappe.get_all("Earning Deduction Rate", filters={"parent": "ssc"}, fields=["*"], order_by="name")

    def test_seed_and_month_boundaries(self):
        seed = next(row[-1] for row in PREDEFINED if row[0] == "ssc")
        self.assertEqual([r["max_base"] for r in seed], [160000, 172940])
        execute()
        for year, minimum, maximum in ((2025, 8000, 160000), (2026, 8647, 172940)):
            for month in (1, 12):
                result = rate_for_month("ssc", year, month)
                self.assertEqual((result["rate"], result["min_base"], result["max_base"]),
                                 (Decimal(22), Decimal(minimum), Decimal(maximum)))
                self.assertEqual(result["max_base"], 20 * result["min_base"])

    def test_idempotent_preserves_rows_parent_and_populated_reference(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        reference = make_earning_deduction_kind()
        reference.append("base_kinds", {"base_kind": "ssc"})
        # Direct child insertion avoids unrelated base-kind business validation.
        child = reference.base_kinds[-1]
        child.parent = reference.name
        child.insert(ignore_permissions=True)
        before = self.snapshot()
        parent = frappe.get_doc("Earning Deduction Kind", "ssc").as_dict()
        execute()
        after = self.snapshot()
        for old, new in zip(before, after):
            old["max_base"] = 160000 if str(old.valid_from) == "2025-01-01" else 172940
            self.assertEqual(old, new)
        execute()
        self.assertEqual(after, self.snapshot())
        self.assertEqual(frappe.db.get_value(child.doctype, child.name, "base_kind"), "ssc")
        current = frappe.get_doc("Earning Deduction Kind", "ssc").as_dict()
        parent.pop("rates")
        current.pop("rates")
        self.assertEqual(parent, current)

    def test_custom_values_and_duplicate_dates_are_logged_and_preserved(self):
        for field, value in (("rate_percent", 23), ("min_base", 9000), ("max_base", 150000)):
            with self.subTest(field=field):
                original = self.rows[0].get(field)
                frappe.db.set_value(self.rows[0].doctype, self.rows[0].name, field, value)
                before = frappe.db.get_value(self.rows[0].doctype, self.rows[0].name, "*", as_dict=True)
                with patch("beeone_app.patches.t2599_ssc_max_base.frappe.logger") as logger:
                    execute()
                    self.assertTrue(logger.return_value.warning.called)
                self.assertEqual(before, frappe.db.get_value(self.rows[0].doctype, self.rows[0].name, "*", as_dict=True))
                frappe.db.set_value(self.rows[0].doctype, self.rows[0].name, field, original)
        duplicate = frappe.copy_doc(self.rows[0])
        duplicate.insert(ignore_permissions=True)
        before = self.snapshot()
        with patch("beeone_app.patches.t2599_ssc_max_base.frappe.logger") as logger:
            execute()
            self.assertTrue(logger.return_value.warning.called)
        self.assertEqual(before, self.snapshot())
