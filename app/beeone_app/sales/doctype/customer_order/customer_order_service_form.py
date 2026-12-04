# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: service fields of the header — state, reserve warehouse, department, shipment date, bank account,
responsible, author, comment (PRD-022).

Source of truth: docs/продажі/замовлення-покупця.md (Поведінка полів › Шапка). The state choice and the lock of the
«Скасоване» group are in `customer_order_status.py` (PRD-033); the totals are counted by `customer_order_lines_form.py`.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Customer Order"
WAREHOUSE_TYPES = ["warehouse", "retail_store"]


def _setting(fieldname):
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _employee():
    return frappe.db.get_value(
        "Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"], "deletion_mark": 0}, "name"
    )


def _document_date(doc):
    return str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]


def _main_bank_account(organization):
    return frappe.db.get_value("Organization", organization, "main_bank_account") if organization else None


def _rows(doc):
    return list(pricing._get(doc, pricing.TABLE, []) or [])


def has_reserve(doc):
    return any(pricing._dec(pricing._get(row, "reserve")) > 0 for row in _rows(doc))


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_customer_order_service(doc):
    pricing._set(doc, "order_state", _setting("new_customer_order_state"))
    if not pricing._get(doc, "reserve_warehouse"):
        pricing._set(doc, "reserve_warehouse", _user_default("warehouse"))
    if not pricing._get(doc, "department"):
        pricing._set(doc, "department", _user_default("department") or _setting("default_department"))
    shipment = pricing._get(doc, "shipment_date")
    if not shipment or str(shipment)[:10] < _document_date(doc):
        pricing._set(doc, "shipment_date", _document_date(doc))
    if not pricing._get(doc, "bank_account"):
        pricing._set(doc, "bank_account", _main_bank_account(pricing._get(doc, "organization")))
    pricing._set(doc, "responsible", _employee())
    if not isinstance(doc, dict):
        doc.owner = frappe.session.user


@on_copy(DOCTYPE)
def on_copy_customer_order_service(doc, source):
    """The state comes from the constant, the date of shipment is the date of the new document; the rest is the original's."""
    pricing._set(doc, "order_state", _setting("new_customer_order_state"))
    for field in ("reserve_warehouse", "department", "bank_account", "comment"):
        pricing._set(doc, field, pricing._get(source, field))
    pricing._set(doc, "shipment_date", _document_date(doc))
    pricing._set(doc, "responsible", _employee())
    if not isinstance(doc, dict):
        doc.owner = frappe.session.user


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "reserve_warehouse")
def on_change_reserve_warehouse(doc, row=None):
    """The reserve is not reset; it is checked against the balances of the new warehouse on posting."""
    warehouse = pricing._get(doc, "reserve_warehouse")
    if warehouse and has_reserve(doc):
        title = frappe.db.get_value("Business Unit", warehouse, "title") or warehouse
        frappe.msgprint(f"Резерв буде перевірено за залишками складу „{title}“")


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "reserve_warehouse")
def reserve_warehouse_choice(doc, row=None):
    return {"unit_type": ["in", WAREHOUSE_TYPES], "deletion_mark": 0}


@choice(DOCTYPE, "department")
def department_choice(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}


@choice(DOCTYPE, "bank_account")
def bank_account_choice(doc, row=None):
    currencies = [doc.get("currency") or "", _setting("accounting_currency") or ""]
    return {"owner_doctype": "Organization", "owner": doc.get("organization") or "", "currency": ["in", currencies]}


@choice(DOCTYPE, "responsible")
def responsible_choice(doc, row=None):
    filters = {"state": ["!=", "dismissed"]}
    if doc.get("organization"):
        filters["organization"] = doc.get("organization")
    return filters
