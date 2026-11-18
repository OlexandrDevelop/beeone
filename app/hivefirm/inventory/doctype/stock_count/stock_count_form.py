# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Stock Count: behaviour of the header — creation, copy, organization, warehouse, date, count period, totals (SKL-021).

Source: docs/склад/інвентаризація-запасів.md (Поведінка полів › Шапка).
The rows and algorithms А19–А21 are SKL-022, the checks are SKL-023.
"""

import frappe

from hivefirm.core.forms import confirm, on_change, on_copy, on_create, totals

DOCTYPE = "Stock Count"
TABLE = "inventory"

CONFIRM_WAREHOUSE = "Табличну частину буде очищено. Продовжити?"
STALE_NOTICE = "Облікові залишки застаріли"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _rows(doc):
    return list(_get(doc, TABLE, None) or [])


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _setting(name):
    from hivefirm.company.settings import get_setting

    return get_setting(name)


def _current_employee():
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name")


def _period_locked(doc):
    """The day of the document is closed by a Period Lock of its organization (or a general one)."""
    day = frappe.utils.getdate(_get(doc, "posting_date") or frappe.utils.today())
    organization = _get(doc, "organization")
    filters = [["organization", "=", organization]] if organization else [["organization", "is", "not set"]]
    records = frappe.get_all("Period Lock", filters=filters, pluck="lock_date", ignore_permissions=True)
    if not records:
        records = frappe.get_all("Period Lock", filters=[["organization", "is", "not set"]], pluck="lock_date", ignore_permissions=True)
    return any(frappe.utils.getdate(d) >= day for d in records if d)


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_stock_count(doc):
    doc.name = None
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_default("organization") or _setting("default_organization")
    doc.warehouse = _user_default("warehouse") or _setting("default_warehouse")
    doc.department = _user_default("department") or _setting("default_department")
    doc.responsible = _current_employee()
    doc.owner = frappe.session.user


@on_copy(DOCTYPE)
def on_copy_stock_count(doc, source):
    # the number is assigned at the first save; the rows are kept together with actual_qty
    doc.name = None
    doc.count_start = None
    doc.count_end = None
    doc.posting_date = frappe.utils.today()


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The warehouse the user has no rights to in the new organization is cleared (RLS of the Business Unit)."""
    warehouse = _get(doc, "warehouse")
    if warehouse and not frappe.has_permission("Business Unit", "read", warehouse):
        doc.warehouse = None


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    if not _rows(doc):
        return
    confirm(CONFIRM_WAREHOUSE, key="clear_inventory")
    doc.set(TABLE, [])


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    """The accounting balances are not recalculated here («Оновити за обліком» is SKL-022): the form is told they are stale."""
    if _rows(doc):
        doc.stale_balances = True


@frappe.whitelist()
def start_count(doc):
    """«Розпочати»: count_start is the date of the document when still empty; a repeated call changes nothing."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if not _get(doc, "count_start"):
        value = _get(doc, "posting_date") or frappe.utils.today()
        doc.set("count_start", value) if hasattr(doc, "set") else doc.update({"count_start": value})
    return _get(doc, "count_start")


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_stock_count_totals(doc):
    surplus = shortage = 0.0
    for row in _rows(doc):
        amount = float(_get(row, "deviation_amount", 0) or 0)
        qty = float(_get(row, "deviation_qty", 0) or 0)
        if qty > 0:
            surplus += amount
        elif qty < 0:
            shortage += abs(amount)
    doc.surplus_amount = round(surplus, 2)
    doc.shortage_amount = round(shortage, 2)


# ---------------------------------------------------------------- availability


def field_state(doc, field):
    """Availability of a header field: {"read_only": bool, "hidden": bool}."""
    from hivefirm.company.settings import is_enabled

    read_only = hidden = False
    if field == "organization":
        hidden = not is_enabled("use_multiple_organizations")
    elif field == "department":
        hidden = (
            frappe.db.count("Business Unit", {"unit_type": "department", "is_group": 0, "deletion_mark": 0}) <= 1
        )
    elif field == "warehouse":
        read_only = bool(_rows(doc))
    elif field in ("posting_date", "posting_time"):
        read_only = _period_locked(doc)
    elif field in ("name", "owner", "surplus_amount", "shortage_amount"):
        read_only = True
    return {"read_only": read_only, "hidden": hidden}


def read_only_fields(doc):
    fields = ("name", "owner", "surplus_amount", "shortage_amount", "warehouse", "posting_date", "posting_time")
    return [f for f in fields if field_state(doc, f)["read_only"]]
