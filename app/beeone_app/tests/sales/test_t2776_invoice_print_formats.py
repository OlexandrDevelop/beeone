# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2776: every print form of the invoice for payment prints its own template, the forms of the customer order print
theirs, and the patch moves the settings of the old form names to the new ones.

Source of truth: docs/продажі/рахунок-на-оплату.md («Друковані форми»: Рахунок на оплату з QR, Комерційна пропозиція,
Рахунок-фактура); docs/продажі/замовлення-покупця.md («Друковані форми»). Frappe takes the template of a standard form
from `<module>/print_format/<scrub(name)>/<scrub(name)>.html`, so each form is named as its folder.
"""

import frappe
from frappe.modules.import_file import import_file_by_path

from beeone_app.patches import t2776_invoice_print_formats as patch
from beeone_app.tests.base import BeeOneTestCase

INVOICE = "Sales Invoice for Payment"
ORDER = "Customer Order"
SETTING = "Print Form Setting"
# print form -> the root element of its template
INVOICE_FORMS = {
    "sales_invoice_for_payment_form": '<div class="sales-invoice-for-payment">',
    "sales_invoice_commercial_offer": '<div class="sales-invoice-commercial-offer">',
    "sales_invoice_proforma": '<div class="sales-invoice-proforma">',
}
ORDER_FORMS = {
    "customer_order": '<div class="customer-order">',
    "invoice_for_payment": '<div class="invoice-for-payment">',
    "commercial_offer": '<div class="commercial-offer">',
}
ROOTS = set(INVOICE_FORMS.values()) | set(ORDER_FORMS.values())


def _item(**values):
    from beeone_app.tests.factories.products import make_item

    return make_item(**values)


def _line(item, qty=1, price=100):
    from beeone_app.tests.factories.sales import _order_line

    return _order_line(item, qty=qty, price=price)


def _json(name):
    return frappe.get_app_path("beeone_app", "sales", "print_format", name, f"{name}.json")


class TestT2776InvoicePrintFormats(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        # T-3064: the forms without a counterpart in 1C are disabled; their templates are still checked here
        for name in ("customer_order", "commercial_offer"):
            frappe.db.set_value("Print Format", name, "disabled", 0)
        self.good = _item()
        self.service = _item(item_type="service")

    def _assert_own_template(self, html, root):
        self.assertIn(root, html)
        self.assertEqual([r for r in ROOTS if r in html], [root])
        self.assertIn(self.good.item_name, html)
        self.assertIn(self.service.item_name, html)

    # ---------------------------------------------------------------- prints

    def test_invoice_forms_are_named_as_their_folders(self):
        for name in INVOICE_FORMS:
            with self.subTest(print_format=name):
                form = frappe.get_doc("Print Format", name)
                self.assertEqual((form.doc_type, form.standard, form.module), (INVOICE, "Yes", "Sales"))
        for name in ORDER_FORMS:
            with self.subTest(print_format=name):
                self.assertEqual(frappe.db.get_value("Print Format", name, "doc_type"), ORDER)
        names = [r.name for r in frappe.get_all("Print Format", filters={"doc_type": INVOICE, "standard": "Yes"})]
        for old in patch.RENAMED:
            self.assertNotIn(old, names)
        self.assertEqual(
            [frappe._(name, lang="uk") for name in INVOICE_FORMS],
            ["Рахунок на оплату", "Комерційна пропозиція", "Рахунок-фактура"],
        )

    def test_invoice_forms_print_their_own_templates(self):
        from beeone_app.tests.factories.sales import make_invoice_for_payment

        invoice = make_invoice_for_payment(inventory=[_line(self.good, qty=2)], services=[_line(self.service, price=50)])
        frappe.db.set_value("Bank Account", invoice.bank_account, "iban", "UA213223130000026007233566001")
        for name in INVOICE_FORMS:
            frappe.db.set_value("Print Format", name, "disabled", 0)  # T-3064: only the menu hides them
        for name, root in INVOICE_FORMS.items():
            with self.subTest(print_format=name):
                html = frappe.get_print(INVOICE, invoice.name, print_format=name, doc=invoice)
                self._assert_own_template(html, root)
        qr_form = frappe.get_print(INVOICE, invoice.name, print_format="sales_invoice_for_payment_form", doc=invoice)
        self.assertIn('alt="QR"', qr_form)
        self.assertIn("Proforma invoice", frappe.get_print(INVOICE, invoice.name, print_format="sales_invoice_proforma",
            doc=invoice))

    def test_order_forms_print_as_before(self):
        from beeone_app.tests.factories.sales import make_customer_order

        order = make_customer_order(inventory=[_line(self.good, qty=2)], services=[_line(self.service, price=50)])
        for name, root in ORDER_FORMS.items():
            with self.subTest(print_format=name):
                html = frappe.get_print(ORDER, order.name, print_format=name, doc=order)
                self._assert_own_template(html, root)

    def test_main_invoice_form_is_the_qr_form(self):
        from beeone_app.company.printing import list_formats, main_format

        self.assertEqual(main_format(INVOICE), "sales_invoice_for_payment_form")
        # T-3064: the menu keeps only the forms that exist in 1C; the other forms still print (by name)
        for name in ("sales_invoice_commercial_offer", "sales_invoice_proforma"):
            frappe.db.set_value("Print Format", name, "disabled", 1)  # as after the migrate
        formats = list_formats(INVOICE)
        self.assertIn("sales_invoice_for_payment_form", formats)
        for name in ("sales_invoice_commercial_offer", "sales_invoice_proforma"):
            self.assertNotIn(name, formats)

    def test_conflict_guard_runs_before_model_sync(self):
        sections = frappe.read_file(frappe.get_app_path("beeone_app", "patches.txt")).split("[post_model_sync]")
        self.assertIn(
            "execute:from beeone_app.patches.t2776_invoice_print_formats import preflight; preflight()",
            sections[0],
        )
        self.assertIn("beeone_app.patches.t2776_invoice_print_formats", sections[1])

    # ---------------------------------------------------------------- patch of the existing sites

    def _old_site(self):
        """The forms under the old names with print settings on them, as before T-2776. «Invoice for Payment» and
        «Commercial Offer» are also synced again under the new names (the migration syncs before the patch);
        «Proforma Invoice» is only under the old name."""
        for old, new in patch.RENAMED.items():
            frappe.rename_doc("Print Format", new, old, force=True, show_alert=False, rebuild_search=False)
            frappe.db.set_value("Print Format", old, "disabled", 0)  # the old sites had them enabled (T-3064)
        for new in ("sales_invoice_for_payment_form", "sales_invoice_commercial_offer"):
            import_file_by_path(_json(new), force=True)
        # the sync sets disabled = 1 (T-3064); a setting cannot name a disabled form, the site had them enabled
        frappe.db.set_value("Print Format", "sales_invoice_commercial_offer", "disabled", 0)
        frappe.db.delete(SETTING, {"ref_doctype": INVOICE})
        setting = frappe.get_doc({
            "doctype": SETTING,
            "ref_doctype": INVOICE,
            "default_print_format": "Invoice for Payment",
            "copies": 4,
            "with_signature": 1,
            "print_language": "en",
            "batch_formats": [
                {"print_format": "Commercial Offer", "copies": 2},
                {"print_format": "Proforma Invoice", "copies": 1},
                {"print_format": "sales_invoice_commercial_offer", "copies": 3},
            ],
        }).insert(ignore_permissions=True)
        frappe.db.set_value("Print Format", "sales_invoice_commercial_offer", "disabled", 1)  # as in the JSON (T-3064)
        frappe.db.delete("Property Setter", {"doc_type": INVOICE, "property": "default_print_format"})
        frappe.make_property_setter(
            {"doctype": INVOICE, "doctype_or_field": "DocType", "property": "default_print_format",
             "value": "Proforma Invoice", "property_type": "Data"},
            validate_fields_for_doctype=False,
        )
        return setting

    def test_patch_moves_the_print_settings_to_the_new_names(self):
        setting = self._old_site()
        for old in patch.RENAMED:
            self.assertTrue(frappe.db.exists("Print Format", old))

        patch.execute()

        for old, new in patch.RENAMED.items():
            with self.subTest(old=old):
                self.assertFalse(frappe.db.exists("Print Format", old))
                self.assertEqual(frappe.db.get_value("Print Format", new, "doc_type"), INVOICE)
        setting.reload()
        self.assertEqual(setting.default_print_format, "sales_invoice_for_payment_form")
        self.assertEqual(
            [(r.print_format, r.copies) for r in setting.batch_formats],
            [("sales_invoice_commercial_offer", 2), ("sales_invoice_proforma", 1),
             ("sales_invoice_commercial_offer", 3)],
        )
        self.assertEqual((setting.copies, setting.with_signature, setting.print_language), (4, 1, "en"))
        self.assertEqual(
            frappe.db.get_value("Property Setter", {"doc_type": INVOICE, "property": "default_print_format"}, "value"),
            "sales_invoice_proforma",
        )
        # the moved settings print: the default form and the batch forms render their own templates
        from beeone_app.tests.factories.sales import make_invoice_for_payment

        invoice = make_invoice_for_payment(inventory=[_line(self.good)], services=[_line(self.service)])
        for name in [setting.default_print_format] + [r.print_format for r in setting.batch_formats]:
            self._assert_own_template(frappe.get_print(INVOICE, invoice.name, print_format=name, doc=invoice),
                INVOICE_FORMS[name])

        # a second run changes nothing
        patch.execute()
        setting.reload()
        self.assertEqual(setting.default_print_format, "sales_invoice_for_payment_form")
        for new in patch.RENAMED.values():
            self.assertTrue(frappe.db.exists("Print Format", new))

    def test_patch_keeps_a_form_of_another_document_with_an_old_name(self):
        frappe.get_doc({
            "doctype": "Print Format",
            "name": "Commercial Offer",
            "doc_type": ORDER,
            "module": "Sales",
            "standard": "No",
            "custom_format": 1,
            "print_format_type": "Jinja",
            "html": "<p>client offer</p>",
        }).insert(ignore_permissions=True)

        patch.execute()

        self.assertEqual(frappe.db.get_value("Print Format", "Commercial Offer", ["doc_type", "html"]),
            (ORDER, "<p>client offer</p>"))
        self.assertEqual(frappe.db.get_value("Print Format", "sales_invoice_commercial_offer", "doc_type"), INVOICE)

    def test_patch_preserves_customized_old_form_and_references(self):
        setting = self._old_site()
        frappe.db.set_value("Print Format", "Invoice for Payment", {
            "standard": "No", "html": "<p>Site invoice</p>", "css": "p { color: red; }",
        })

        patch.execute()
        patch.execute()

        setting.reload()
        self.assertEqual(setting.default_print_format, "sales_invoice_for_payment_form")
        self.assertEqual(frappe.db.get_value("Print Format", setting.default_print_format,
            ["standard", "html", "css"]), ("No", "<p>Site invoice</p>", "p { color: red; }"))

    def test_patch_rejects_conflicts_before_changing_forms_or_references(self):
        setting = self._old_site()
        # A conflicting standard form must be protected too, not just custom (standard=No) forms.
        frappe.db.set_value("Print Format", "sales_invoice_commercial_offer", "css", "p { color: blue; }")
        before_forms = frappe.get_all("Print Format", fields=["*"], order_by="name")
        setting.reload()
        before_setting = setting.as_dict()
        before_properties = frappe.get_all("Property Setter", filters={"doc_type": INVOICE},
            fields=["*"], order_by="name")

        for attempt in range(2):
            with self.subTest(attempt=attempt):
                for run in (patch.preflight, patch.execute):
                    with self.assertRaises(frappe.ValidationError) as error:
                        run()
                    self.assertIn("sales_invoice_commercial_offer", str(error.exception))
                    self.assertIn("css", str(error.exception))
                self.assertEqual(frappe.get_all("Print Format", fields=["*"], order_by="name"), before_forms)
                setting.reload()
                self.assertEqual(setting.as_dict(), before_setting)
                self.assertEqual(frappe.get_all("Property Setter", filters={"doc_type": INVOICE},
                    fields=["*"], order_by="name"), before_properties)
