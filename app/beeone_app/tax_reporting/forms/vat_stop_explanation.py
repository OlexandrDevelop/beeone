# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""VAT Stop Explanation (J1312603): created from a Tax Invoice with suspended status."""

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.forms import common as c


def execute(filters=None):
    # This form is generated from a Regulated Report of kind vat_stop_explanation,
    # which is created by make_stop_explanation() from a Tax Invoice
    return c.COLUMNS, []


def run_controls(filters):
    return []


@frappe.whitelist()
def make_stop_explanation(doctype, name):
    """Create a Regulated Report of kind vat_stop_explanation from a suspended Tax Invoice."""
    if doctype not in ("Tax Invoice", "Tax Invoice Adjustment"):
        raise frappe.ValidationError(_("Невірний тип документа"))

    doc = frappe.get_doc(doctype, name)

    # Check if suspended
    if doc.get("erpn_status") != "suspended":
        raise frappe.ValidationError(_("ПН не зупинена"))

    # Get organization
    organization = doc.get("organization")
    if not organization:
        raise frappe.ValidationError(_("Організація не визначена"))

    # Create Regulated Report
    report_date = getdate(doc.get("date") or frappe.utils.today())

    report = frappe.new_doc("Regulated Report")
    report.organization = organization
    report.kind = "vat_stop_explanation"
    report.report_type = "original"
    report.period_from = report_date
    report.period_to = report_date
    report.rows = []

    # Add a row for the suspended document
    report.append("rows", {
        "row_code": "DOC",
        "line_name": f"ПН {doc.number} від {report_date.strftime('%d.%m.%Y')}",
        "value": frappe.db.get_value(doctype, name, "total_sum_hrn") or 0
    })

    report.save()
    return report.name
