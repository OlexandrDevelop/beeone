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
        """The client parses the input (JS flt with the boot format) and sends a plain number; the format must be known to it."""
        import re

        path = frappe.get_app_path("frappe", "public", "js", "frappe", "utils", "number_format.js")
        with open(path) as f:
            self.assertTrue(re.search(r'"# ###,##":\s*\{\s*decimal_str: ",",\s*group_sep: " "', f.read()))
        # the server keeps a plain number as it is
        self.assertEqual(flt(1234.5), 1234.5)
        self.assertEqual(flt("1234.5"), 1234.5)
