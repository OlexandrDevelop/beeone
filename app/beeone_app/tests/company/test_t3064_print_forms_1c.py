# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3064: the print menu of the documents that exist in UTP 1.2.76.1 shows only the forms of 1C; the documents without a
UTP counterpart keep theirs; a setting that points at a disabled form falls back to the main «(1С)» form.

Source of truth: docs/компанія/друковані-форми-1с.md («Відповідність doctype BeeOne ↔ УТП», «Вимкнені форми»);
ref/1c-utp-1.2.76.1/utp-1.2.76.1-print-forms.csv.
"""

import frappe

from beeone_app.company.printing import effective_setting, list_formats, main_format
from beeone_app.tests.base import BeeOneTestCase

SETTING = "Print Form Setting"

# doctype of UTP -> forms of BeeOne that stay in the menu (their name is a form of the 1C document) besides «… (1С)»
ENABLED = {
    "Customer Order": {"invoice_for_payment"},
    "Sales Invoice for Payment": {"sales_invoice_for_payment_form"},
    "Sales Shipment": {"sales_shipment"},
    "Reconciliation Act": set(),
    "Service Act": set(),
    "Stock Transfer": set(),
    "Stock Write-off": set(),
    "Stock Surplus": set(),
    "Cash Receipt": {"cash_receipt_order"},
    "Cash Payment": {"cash_payment_order"},
    "Payment Order": {"payment_order_print"},
}
# forms without a counterpart in 1C: disabled on a site without beeone_vimax
DISABLED = {
    "Customer Order": {"commercial_offer", "customer_order", "sales_receipt", "work_order"},
    "Sales Invoice for Payment": {"sales_invoice_commercial_offer", "sales_invoice_proforma"},
    "Sales Shipment": {"commission_transfer_note", "sales_shipment_invoice", "waybill", "ТТН 2026", "Складська видаткова",
        "serial_list"},  # T-3065: replaced by «Список серійних номерів (Видаткова накладна) (1С)»
    "Reconciliation Act": {"reconciliation_act_form"},  # T-3065: replaced by «Акт звірки (1С)»
    "Service Act": {"service_act", "invoice"},
    "Stock Transfer": {"stock_transfer_note", "transfer_issue_note"},
    "Stock Write-off": {"stock_write_off_act"},
    "Stock Surplus": {"stock_surplus_act"},
    "Cash Receipt": {"cash_receipt_slip"},
    "Payment Order": {"payment_order_register"},
}


class TestT3064PrintForms1C(BeeOneTestCase):
    def test_mapped_doctype_menu_has_only_1c_forms(self):
        for doctype, kept in ENABLED.items():
            with self.subTest(doctype=doctype):
                formats = set(list_formats(doctype))
                onec = {name for name in formats if name.endswith(" (1С)")}
                self.assertTrue(onec, f"{doctype}: no «(1С)» form in the menu")
                self.assertEqual(formats, onec | kept)
                self.assertFalse(formats & DISABLED.get(doctype, set()))

    def test_disabled_forms_are_off_in_the_database(self):
        for doctype, names in DISABLED.items():
            for name in names:
                with self.subTest(form=name):
                    self.assertEqual(frappe.db.get_value("Print Format", name, "doc_type"), doctype)
                    self.assertEqual(frappe.db.get_value("Print Format", name, "disabled"), 1)

    def test_form_of_1c_name_stays_enabled(self):
        # «Рахунок на оплату» of the customer order exists in UTP (csv)
        for name in ("invoice_for_payment", "sales_shipment", "sales_invoice_for_payment_form"):
            self.assertEqual(frappe.db.get_value("Print Format", name, "disabled"), 0, name)

    def test_doctype_without_utp_counterpart_keeps_its_forms(self):
        doctype = "Asset Revaluation"  # T-3068: «Модернізація майна» (МодернизацияОС) now has the 1C forms ОЗ-2
        all_forms = set(frappe.get_all("Print Format", filters={"doc_type": doctype}, pluck="name"))
        self.assertIn("asset_revaluation_act", all_forms)
        self.assertEqual(set(list_formats(doctype)), all_forms)
        self.assertEqual(frappe.db.count("Print Format", {"doc_type": doctype, "disabled": 1}), 0)

    def _general_setting(self, doctype, form):
        """The general (no user) setting of the document type pointing at the form; written directly: the setting
        validation does not accept a disabled form, but a site migrated from before T-3064 holds such a row."""
        frappe.db.delete(SETTING, {"ref_doctype": doctype})
        frappe.db.sql(
            """insert into "tabPrint Form Setting" (name, creation, modified, owner, modified_by, ref_doctype,
            default_print_format, copies) values (%s, now(), now(), 'Administrator', 'Administrator', %s, %s, 1)""",
            (f"ALL:{doctype}", doctype, form),
        )

    def test_setting_with_disabled_form_falls_back_to_main_1c_form(self):
        doctype = "Customer Order"
        main = main_format(doctype)
        self.assertEqual(main, "Замовлення покупця (1С)")
        self._general_setting(doctype, "commercial_offer")
        self.assertEqual(effective_setting(doctype)["default_print_format"], main)
        self.assertEqual(list_formats(doctype)[0], main)

    def test_setting_with_enabled_form_is_kept(self):
        doctype = "Cash Payment"
        self._general_setting(doctype, "cash_payment_order")
        self.assertEqual(effective_setting(doctype)["default_print_format"], "cash_payment_order")
