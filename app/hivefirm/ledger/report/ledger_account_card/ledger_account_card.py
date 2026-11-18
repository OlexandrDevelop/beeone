"""Script Report «Ledger Account Card» (BUH-011): skeleton with parameters and access; rows are built in BUH-134…137."""

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate, nowdate

SIDES = ("debit", "credit", "both")
DEFAULT_LIMIT = 5000
ROLES = ("Бухгалтер", "Керівник")


def execute(filters=None):
    filters = frappe._dict(filters or {})
    check_access()
    apply_defaults(filters)
    validate_filters(filters)
    return get_columns(), []


def check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def apply_defaults(filters):
    today = getdate(nowdate())
    filters.setdefault("date_from", get_first_day(today))
    filters.setdefault("date_to", get_last_day(today))
    if not filters.get("side"):
        filters.side = "both"
    if not filters.get("limit"):
        filters.limit = DEFAULT_LIMIT


def validate_filters(filters):
    if not filters.get("account"):
        frappe.throw(_("Account is not specified"))
    if isinstance(filters.get("organization"), (list, tuple, set)):
        frappe.throw(_("Specify a single organization"))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_("Period From must not be after Period To"))
    if filters.side not in SIDES:
        frappe.throw(_("Invalid side: {0}").format(filters.side))
    if int(filters.limit) <= 0:
        frappe.throw(_("Row limit must be positive"))


def get_columns():
    return [
        {"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
        {"fieldname": "registrar", "label": _("Document"), "fieldtype": "Data", "width": 240},
        {"fieldname": "content", "label": _("Operation"), "fieldtype": "Data", "width": 200},
        {"fieldname": "own_subconto", "label": _("Account Subconto"), "fieldtype": "Data", "width": 200},
        {"fieldname": "corr_account", "label": _("Correspondent Account"), "fieldtype": "Data", "width": 120},
        {"fieldname": "corr_subconto", "label": _("Correspondent Subconto"), "fieldtype": "Data", "width": 200},
        {"fieldname": "debit", "label": _("Debit"), "fieldtype": "Currency", "width": 120},
        {"fieldname": "credit", "label": _("Credit"), "fieldtype": "Currency", "width": 120},
        {"fieldname": "running_balance", "label": _("Balance"), "fieldtype": "Data", "width": 140},
    ]
