"""T-2905: System Settings.date_format dd.mm.yyyy; the patch changes only the stock dd-mm-yyyy."""
import frappe

from beeone_app.core.localization import apply_date_format
from beeone_app.tests.base import BeeOneTestCase


class TestDateFormat(BeeOneTestCase):
    def test_patch(self):
        old = frappe.db.get_single_value("System Settings", "date_format")
        old_default = frappe.db.get_default("date_format")
        try:
            frappe.db.set_single_value("System Settings", "date_format", "dd-mm-yyyy")
            apply_date_format()
            self.assertEqual("dd.mm.yyyy", frappe.db.get_single_value("System Settings", "date_format"))
            self.assertEqual("dd.mm.yyyy", frappe.db.get_default("date_format"))
            # T-2906: a site patched by T-2905 has the Single only; the default (boot, str_to_user) follows
            frappe.db.set_default("date_format", "dd-mm-yyyy")
            apply_date_format()
            self.assertEqual("dd.mm.yyyy", frappe.db.get_default("date_format"))
            frappe.db.set_single_value("System Settings", "date_format", "yyyy-mm-dd")
            apply_date_format()
            self.assertEqual("yyyy-mm-dd", frappe.db.get_single_value("System Settings", "date_format"))
        finally:
            frappe.db.set_single_value("System Settings", "date_format", old)
            frappe.db.set_default("date_format", old_default)
            frappe.clear_cache()
