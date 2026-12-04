"""T-2609: the predefined VAT rates of docs/номенклатура/ставки-пдв.md («Предвизначені елементи»).

A new site gets them from after_install (beeone_app.core.install.ensure_seed_data), an existing one from the patch
beeone_app.patches.t2609_supplied_vat_rates: additive, repeatable, the user's rates and their references are kept.
"""

import frappe

from beeone_app.patches.t2609_supplied_vat_rates import execute
from beeone_app.products.doctype.vat_rate.vat_rate import ensure_supplied_rates
from beeone_app.tests.base import HiveFirmTestCase

# «Предвизначені елементи»: identifier -> (name, kind, rate)
DOCS = {
    "vat_20": ("20 %", "taxable", 20),
    "vat_7": ("7 %", "taxable", 7),
    "vat_14": ("14 %", "taxable", 14),
    "vat_0": ("0 %", "taxable", 0),
    "vat_exempt": ("Без ПДВ", "exempt", 0),
    "vat_not_object": ("Не об'єкт", "not_object", 0),
}


def _rate(name):
    row = frappe.db.get_value("VAT Rate", name, ["vat_name", "vat_kind", "rate", "disabled", "vat_code"], as_dict=True)
    return row and (row.vat_name, row.vat_kind, int(row.rate))


class TestT2609SuppliedVatRates(HiveFirmTestCase):
    def test_install_hook_and_patch_are_registered(self):
        import beeone_app.hooks as hooks
        from pathlib import Path

        self.assertIn("beeone_app.core.install.after_install", hooks.after_install)
        source = Path(frappe.get_app_path("beeone_app", "core", "install.py")).read_text(encoding="utf-8")
        self.assertIn("ensure_supplied_rates()", source)
        patches = Path(frappe.get_app_path("beeone_app", "patches.txt")).read_text(encoding="utf-8").split()
        self.assertIn("beeone_app.patches.t2609_supplied_vat_rates", patches)

    def test_site_has_the_documented_rates(self):
        # the test site is a clean install (dev/stack.sh reset): the rates come from the install, not from a test
        for name, expected in DOCS.items():
            with self.subTest(name=name):
                self.assertEqual(_rate(name), expected)
                self.assertRegex(frappe.db.get_value("VAT Rate", name, "vat_code"), r"^\d{3}$")
                self.assertEqual(frappe.db.get_value("VAT Rate", name, "disabled"), 0)

    def test_missing_rates_are_created_and_patch_is_repeatable(self):
        frappe.db.delete("VAT Rate", {"name": ["in", list(DOCS)]})
        execute()
        first = {name: _rate(name) for name in DOCS}
        self.assertEqual(first, DOCS)
        codes = frappe.get_all("VAT Rate", filters={"name": ["in", list(DOCS)]}, pluck="vat_code")
        count = frappe.db.count("VAT Rate")
        self.assertEqual(execute(), None)
        self.assertEqual(ensure_supplied_rates(), [])
        self.assertEqual(frappe.db.count("VAT Rate"), count)
        self.assertEqual(sorted(codes), sorted(frappe.get_all("VAT Rate", filters={"name": ["in", list(DOCS)]}, pluck="vat_code")))

    def test_existing_rates_are_kept_with_their_references(self):
        """A populated site: a user's 20 % and «Без ПДВ» stay as they are, the rest is added."""
        from beeone_app.tests.factories.products import make_vat_rate

        frappe.db.delete("VAT Rate", {"name": ["in", list(DOCS)]})
        own20 = make_vat_rate(vat_name="ПДВ 20", rate=20).name
        own_exempt = make_vat_rate(vat_name="Без ПДВ", vat_kind="exempt", rate=0).name
        contact = frappe.get_doc({"doctype": "Contact", "first_name": "T-2609 reference",
                                  "links": [{"link_doctype": "VAT Rate", "link_name": own20}]}).insert(ignore_permissions=True)
        before = {name: frappe.db.get_value("VAT Rate", name, ["vat_code", "vat_name", "vat_kind", "rate", "modified"], as_dict=True)
                  for name in (own20, own_exempt)}
        execute()
        execute()
        self.assertFalse(frappe.db.exists("VAT Rate", "vat_20"), "a taxable rate is unique: the user's 20 % is kept")
        self.assertFalse(frappe.db.exists("VAT Rate", "vat_exempt"), "the name «Без ПДВ» is taken by the user's rate")
        for name in ("vat_7", "vat_14", "vat_0", "vat_not_object"):
            self.assertEqual(_rate(name), DOCS[name])
        for name, row in before.items():
            self.assertEqual(frappe.db.get_value("VAT Rate", name, ["vat_code", "vat_name", "vat_kind", "rate", "modified"], as_dict=True), row)
        self.assertEqual(frappe.get_doc("Contact", contact.name).links[0].link_name, own20)
        self.assertEqual(frappe.db.count("VAT Rate", {"vat_kind": "taxable", "rate": 20}), 1)

    def test_supplied_rates_are_protected(self):
        doc = frappe.get_doc("VAT Rate", "vat_exempt")
        doc.vat_kind = "not_object"
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)
        doc.reload()
        with self.assertRaises(frappe.ValidationError):
            doc.delete(ignore_permissions=True)
        doc.reload()
        doc.vat_name = "Звільнено"
        doc.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("VAT Rate", "vat_exempt", "vat_name"), "Звільнено")
