# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: general save checks — mandatory header fields and totals (PRD-043).

Source of truth: docs/продажі/рахунок-на-оплату.md (section «Перевірки при записі і проведенні», rows «запис»).
The ownership checks are in PRD-040…042; a document without rows is a valid draft (the rows are required on post, PRD-044).
"""

from decimal import Decimal

import frappe
from frappe import _

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_registry as registry
from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_registry import save_check

TOLERANCE = Decimal("0.01")

# in this order; the message names the first empty field
MANDATORY_FIELDS = (
    ("organization", "Організація"),
    ("counterparty", "Контрагент"),
    ("contract", "Договір"),
    ("currency", "Валюта документа"),
    ("bank_account", "Банківський рахунок"),
    ("due_date", "Оплатити до"),
)

TOTALS = (
    ("document_amount", "total"),
    ("vat_amount", "vat_amount"),
    ("discount_amount", "discount_amount"),
)


@save_check
def check_mandatory_fields(doc):
    for fieldname, label in MANDATORY_FIELDS:
        if pricing._get(doc, fieldname) in (None, ""):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)


@save_check
def check_totals_match_rows(doc):
    """The totals equal the sums of the rows; a mismatch is repaired, not rejected."""
    rows = pricing.sale_rows(doc)  # «Товари» and «Послуги» (T-2760)
    for fieldname, column in TOTALS:
        expected = sum((pricing._dec(pricing._get(row, column)) for row in rows), Decimal(0))
        if abs(pricing._dec(pricing._get(doc, fieldname)) - expected) > TOLERANCE:
            pricing.recalc_totals(doc)
            return


def _run_mandatory_check_first():
    """The mandatory fields are checked before the ownership checks of PRD-040…042 (and the older header check)."""
    key = registry._key(check_mandatory_fields)
    checks = registry._SAVE_CHECKS
    first = checks.pop(key)
    checks_rest = dict(checks)
    checks.clear()
    checks[key] = first
    checks.update(checks_rest)


_run_mandatory_check_first()
