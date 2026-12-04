"""PDV-008 report structure: Tax Invoice Register (1C: Журнал-реєстр податкових накладних).

Defines filters, columns, groupings and variants of docs/пдв/звіт-реєстр-пн.md
only. Row selection, deadlines, "documents without tax invoice" rows and the
reconciliation with the VAT registers belong to the behavior tasks.
"""

import json
from copy import deepcopy
from pathlib import Path

import frappe
from frappe.utils import date_diff, flt, get_first_day, get_last_day, getdate, nowdate

from beeone_app.ledger.report import structure

REPORT = "Tax Invoice Register"
MAX_PERIOD_DAYS = 366

GROUPINGS = {
    "default": ["direction", "kind", "document"],
    "counterparty": ["counterparty", "document"],
    "status": ["erpn_status", "document"],
    "month": ["month", "document"],
}

VARIANTS = {
    "Issued Tax Invoices": {"direction": "issued", "grouping": "status"},
    "Received Tax Invoices (credit)": {
        "direction": "received", "date_kind": "registration_date", "grouping": "counterparty"},
    "Overdue Registrations": {"overdue_only": 1},
    "Documents Without Tax Invoice": {"show_missing": 1, "only_missing": 1},
}


def _definition():
    path = Path(__file__).with_name("tax_invoice_register.json")
    return json.loads(path.read_text(encoding="utf-8"))


def get_filters():
    """Return an independent copy of the filter definitions with period defaults."""
    filters = deepcopy(_definition()["filters"])
    today = nowdate()
    for row in filters:
        if row["fieldname"] == "date_from":
            row["default"] = str(get_first_day(today))
        elif row["fieldname"] == "date_to":
            row["default"] = str(get_last_day(today))
    return filters


def get_columns():
    """Return an independent copy of the column definitions."""
    return deepcopy(_definition()["columns"])


def _period(date):
    return getdate(date).strftime("%m.%Y") if date else None


def _days_left(deadline, status):
    return date_diff(getdate(deadline), getdate(nowdate())) if deadline and status != "registered" else None


def _rows(filters):
    organization = filters.get("organization")
    start, end = getdate(filters.get("date_from")), getdate(filters.get("date_to"))
    direction = filters.get("direction") or "both"
    base = {"organization": organization, "docstatus": 1, "deletion_mark": 0}
    if filters.get("counterparty"):
        base["counterparty"] = filters["counterparty"]
    rows = []
    if direction in ("both", "issued"):
        by_registration = filters.get("date_kind") == "registration_date"
        for doc in frappe.get_all(
            "Tax Invoice",
            filters=base,
            fields=["name", "invoice_date", "invoice_number", "counterparty", "buyer_tin", "total_base", "total_vat",
                    "erpn_status", "erpn_reg_number", "erpn_reg_date", "register_deadline"],
        ):
            date = (doc.erpn_reg_date if by_registration else doc.invoice_date)
            if date and start <= getdate(date) <= end:
                rows.append({
                    "direction": "issued", "kind": "ПН", "document_type": "Tax Invoice", "document": doc.name,
                    "invoice_date": doc.invoice_date, "invoice_number": doc.invoice_number, "counterparty": doc.counterparty,
                    "tin": doc.buyer_tin, "base": flt(doc.total_base), "vat_amount": flt(doc.total_vat),
                    "erpn_status": doc.erpn_status, "erpn_reg_number": doc.erpn_reg_number,
                    "erpn_reg_date": getdate(doc.erpn_reg_date) if doc.erpn_reg_date else None,
                    "register_deadline": doc.register_deadline, "days_left": _days_left(doc.register_deadline, doc.erpn_status),
                    "tax_period": _period(doc.invoice_date),
                })
        for doc in frappe.get_all(
            "Tax Invoice Adjustment",
            filters=base,
            fields=["name", "adjustment_date", "adjustment_number", "counterparty", "tax_invoice", "delta_base", "delta_vat",
                    "erpn_status", "erpn_reg_number", "erpn_reg_date", "register_deadline"],
        ):
            date = doc.erpn_reg_date if by_registration else doc.adjustment_date
            if date and start <= getdate(date) <= end:
                rows.append({
                    "direction": "issued", "kind": "РК", "document_type": "Tax Invoice Adjustment", "document": doc.name,
                    "invoice_date": doc.adjustment_date, "invoice_number": doc.adjustment_number, "counterparty": doc.counterparty,
                    "tin": frappe.db.get_value("Tax Invoice", doc.tax_invoice, "buyer_tin") if doc.tax_invoice else None,
                    "base": flt(doc.delta_base), "vat_amount": flt(doc.delta_vat), "erpn_status": doc.erpn_status,
                    "erpn_reg_number": doc.erpn_reg_number,
                    "erpn_reg_date": getdate(doc.erpn_reg_date) if doc.erpn_reg_date else None,
                    "register_deadline": doc.register_deadline, "days_left": _days_left(doc.register_deadline, doc.erpn_status),
                    "tax_period": _period(doc.adjustment_date),
                })
    if direction in ("both", "received"):
        by_registration = direction == "received" or filters.get("date_kind") == "registration_date"
        for doc in frappe.get_all(
            "Incoming Tax Invoice",
            filters=base,
            fields=["name", "supplier_invoice_date", "supplier_invoice_number", "counterparty", "total_base", "total_vat",
                    "erpn_reg_number", "erpn_reg_date"],
        ):
            date = doc.erpn_reg_date if by_registration else doc.supplier_invoice_date
            if date and start <= getdate(date) <= end:
                rows.append({
                    "direction": "received", "kind": "ПН", "document_type": "Incoming Tax Invoice", "document": doc.name,
                    "invoice_date": doc.supplier_invoice_date, "invoice_number": doc.supplier_invoice_number,
                    "counterparty": doc.counterparty, "tin": frappe.db.get_value("Counterparty", doc.counterparty, "itn"),
                    "base": flt(doc.total_base), "vat_amount": flt(doc.total_vat),
                    "erpn_status": "registered" if doc.erpn_reg_number else "not_registered",
                    "erpn_reg_number": doc.erpn_reg_number,
                    "erpn_reg_date": getdate(doc.erpn_reg_date) if doc.erpn_reg_date else None,
                    "register_deadline": None, "days_left": None, "tax_period": _period(doc.erpn_reg_date),
                })
    if filters.get("erpn_status"):
        wanted = filters["erpn_status"] if isinstance(filters["erpn_status"], (list, tuple)) else str(filters["erpn_status"]).split(",")
        rows = [r for r in rows if r["erpn_status"] in wanted]
    if filters.get("overdue_only"):
        rows = [r for r in rows if r["days_left"] is not None and r["days_left"] < 0]
    return sorted(rows, key=lambda r: (str(r["invoice_date"] or ""), r["document"]))


# the tab «Структура»: the dimensions of GROUPINGS (docs/пдв/звіт-реєстр-пн.md) above the documents
DIMENSIONS = (
    ("direction", "Direction"),
    ("kind", "Document Kind"),
    ("counterparty", "Counterparty"),
    ("erpn_status", "ERPN Status"),
    ("month", "Tax Period"),
)
DIRECTION_LABELS = {"issued": "Issued", "received": "Received"}


def get_report_structure(filters=None):
    """The tab «Структура»: direction → kind by default (GROUPINGS «default»; without a choice the documents go in
    date order as before); the resource is the base over the VAT."""
    return structure.declare(
        DIMENSIONS,
        [level for level in GROUPINGS["default"] if level != "document"],
        [("amount", "Amount", (("base", "Base"), ("vat_amount", "VAT")))],
    )


def _regroup(rows, levels):
    """The documents under the levels the user chose, with the base and the VAT of every group."""
    dimensions = {
        "direction": (lambda r: r["direction"], lambda r: frappe._(DIRECTION_LABELS.get(r["direction"], r["direction"]))),
        "kind": (lambda r: r["kind"], lambda r: r["kind"]),
        "counterparty": (lambda r: r["counterparty"] or "", lambda r: r["counterparty"] or ""),
        "erpn_status": (lambda r: r["erpn_status"] or "", lambda r: frappe._(r["erpn_status"] or "")),
        "month": (lambda r: r["tax_period"] or "", lambda r: r["tax_period"] or "", lambda r: (r["tax_period"] or "")[3:] + (r["tax_period"] or "")[:2]),
    }
    out = structure.regroup(
        rows, levels, dimensions, dict.fromkeys(("base", "vat_amount"), "sum"), label_field="document", detail=True
    )
    for row in out:
        if row.get("is_group"):
            row.pop("document_type", None)  # the label of a group is not a document
    return out


def execute(filters=None):
    """Issued and received invoices and adjustments of the period with the ERPN statuses (docs/пдв/звіт-реєстр-пн.md);
    sorted by the date of the document. The rows «without a tax invoice» are not shown here."""
    filters = frappe._dict(filters or {})
    columns = get_columns()
    if not (filters.get("organization") and filters.get("date_from") and filters.get("date_to")):
        return columns, []
    if date_diff(filters.date_to, filters.date_from) > MAX_PERIOD_DAYS:
        frappe.throw(frappe._("Період не може бути довшим за 366 днів"))
    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    rows = _rows(filters)
    levels = structure.chosen_levels(report, settings)
    if levels:
        rows = _regroup(rows, levels)
    return structure.stack(columns, rows, report, settings)
