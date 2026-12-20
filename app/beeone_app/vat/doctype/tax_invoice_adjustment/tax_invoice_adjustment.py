# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Tax Invoice Adjustment document (PDV-007): structure and numbering.

Totals, checks at posting and movements (T-2263) are in tax_invoice_adjustment_movements.py; filling from the
invoice and the ERPN exchange are added by later tasks.
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "РК"

# «Складений» field `base_document` of docs/пдв/розрахунок-коригування.md; Debt Adjustment is added
# together with its DocType
BASE_DOCUMENT_TYPES = ("Customer Return", "Sales Shipment", "Service Act", "Debt Adjustment")


class TaxInvoiceAdjustment(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from beeone_app.vat.doctype.tax_invoice_adjustment.tax_invoice_adjustment_movements import recalculate

        recalculate(self)
        self.fill_register_deadline()
        self.check_conditional_mandatory()
        self.check_invoice_registered()
        document_type = self.get("base_document_type")
        if document_type and document_type not in BASE_DOCUMENT_TYPES:
            frappe.throw(
                _("Тип документа „{0}“ недопустимий для поля „{1}“").format(document_type, _("Base Document"))
            )

    def before_submit(self):
        from beeone_app.vat.doctype.tax_invoice_adjustment import tax_invoice_adjustment_movements as movements

        movements.ensure_movement_registers()
        movements.recalculate(self)
        self.assign_adjustment_number()
        movements.check_before_posting(self)

    def _check_before_unpost(self):
        super()._check_before_unpost()
        from beeone_app.vat.doctype.tax_invoice_adjustment import tax_invoice_adjustment_movements as movements

        movements.check_before_unpost(self)

    def make_movements(self):
        from beeone_app.vat.doctype.tax_invoice_adjustment import tax_invoice_adjustment_movements as movements

        return movements.make_movements(self)

    def fill_register_deadline(self):
        """`register_deadline` of the calculation by PKU art. 201.10 from `adjustment_date` (T-3028)."""
        from beeone_app.vat.doctype.tax_invoice.tax_invoice import registration_deadline

        date = self.get("adjustment_date")
        self.register_deadline = registration_deadline(date) if date else None

    def check_invoice_registered(self):
        """«Коригувати можна лише зареєстровану ПН»: checked when the invoice of the document is set or changed."""
        invoice = self.get("tax_invoice")
        if not invoice:
            return
        before = None if self.is_new() else self.get_doc_before_save()
        if before is not None and before.get("tax_invoice") == invoice:
            return
        if frappe.db.get_value("Tax Invoice", invoice, "erpn_status") != "registered":
            frappe.throw(_("Коригувати можна лише зареєстровану ПН"))

    def assign_adjustment_number(self):
        """The first posting takes the next number of the organization in the calendar year of `adjustment_date`
        («<№>/<філія>», the counter is separate from the one of the tax invoices); a repeated posting keeps it."""
        if self.get("adjustment_number"):
            return
        year = getdate(self.get("adjustment_date") or self.get("posting_date")).year
        frappe.db.sql("select name from `tabOrganization` where name = %s for update", self.organization)
        head = (
            "cast(split_part(adjustment_number, '/', 1) as integer)"
            if frappe.db.db_type == "postgres"
            else "cast(substring_index(adjustment_number, '/', 1) as unsigned)"
        )
        last = frappe.db.sql(
            f"""select coalesce(max({head}), 0) from `tabTax Invoice Adjustment`
               where organization = %s and extract(year from adjustment_date) = %s and adjustment_number like '%%/%%'""",
            (self.organization, year),
        )[0][0]
        self.adjustment_number = f"{cint(last) + 1}/1"

    def check_conditional_mandatory(self):
        """The platform does not enforce `mandatory_depends_on` on the server, so the conditions are checked here."""
        required = ()
        if frappe.flags.get("in_migration_utp"):
            return  # 1С kept no base document on «Додаток 2»
        if self.adjustment_reason in ("return", "price_change"):
            required = ("base_document",)
        elif self.adjustment_reason == "other":
            required = ("comment",)
        missing = [self.meta.get_label(name) for name in required if not self.get(name)]
        if missing:
            frappe.throw(
                _("Не заповнено обов'язкові поля: {0}").format(", ".join(_(label) for label in missing)),
                frappe.MandatoryError,
            )
