"""T-2784: numbers look as «21 330,10» in the client boot, the export and the parsing of input."""
import frappe
from frappe.utils import flt

from beeone_app.tests.base import BeeOneTestCase


class TestNumberFormat(BeeOneTestCase):
    def test_hook_pattern(self):
        from frappe.beeone.localization import get_number_pattern

        self.assertEqual(get_number_pattern("uk"), "# ###,##")
        self.assertEqual(get_number_pattern("en"), "# ###,##")

    def test_export_text(self):
        from frappe.beeone.localization import format_number
        from frappe.beeone.report_variants import stack_text

        self.assertEqual(format_number(21330.1, 2, "uk"), "21 330,10")
        column = {"bo_stack": [{"label": "x", "fieldtype": "Currency", "precision": 2}]}
        self.assertEqual(stack_text(column, [21330.1]), "21 330,10")

    def test_boot_and_patch(self):
        from beeone_app.core.localization import apply_number_format

        old = frappe.db.get_single_value("System Settings", "number_format")
        try:
            frappe.db.set_single_value("System Settings", "number_format", "#,###.##")
            apply_number_format()
            self.assertEqual(frappe.db.get_single_value("System Settings", "number_format"), "# ###,##")
            apply_number_format()  # idempotent
            frappe.local.lang = "uk"
            from frappe.boot import get_bootinfo

            self.assertEqual(get_bootinfo().sysdefaults["number_format"], "# ###,##")
        finally:
            frappe.db.set_single_value("System Settings", "number_format", old)
            frappe.clear_cache()

    def test_input_with_comma(self):
        old = frappe.db.get_single_value("System Settings", "number_format")
        try:
            frappe.db.set_single_value("System Settings", "number_format", "# ###,##")
            frappe.clear_cache()
            self.assertEqual(flt("1 234,5"), 1234.5)
        finally:
            frappe.db.set_single_value("System Settings", "number_format", old)
            frappe.clear_cache()
