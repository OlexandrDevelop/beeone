# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Warehouse Issue Order: «При створенні», «При копіюванні», «При зміні» of the header, fill by the basis (A25), totals
(SKL-068).

Source of truth: docs/склад/видатковий-ордер.md (A25, «Поведінка полів › Шапка», «Підсумки документа»).
Rows and their checks are SKL-069 / SKL-070.
"""

import frappe
from frappe.utils import flt

from hivefirm.core.forms import on_change, on_copy, on_create, totals

DOCTYPE = "Warehouse Issue Order"
TO_SHIP = "Stock To Ship"
IN_WAREHOUSES = "Stock In Warehouses"
SERIALS = "Serial Numbers Stock"
TABLE = "inventory"
SERIAL_TABLE = "serial_numbers"


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        value = obj.get(key)
    else:
        value = obj.get(key) if hasattr(obj, "get") else getattr(obj, key, None)
    return default if value is None else value


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _rows(doc, table=TABLE):
    return list(_get(doc, table, []) or [])


def _set_rows(doc, table, rows):
    if hasattr(doc, "set"):
        doc.set(table, rows)
    else:
        doc[table] = rows


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _basis(doc):
    """(doctype, name) of the basis document, or (None, None)."""
    name = _get(doc, "basis_document")
    if not name:
        return None, None
    return _get(doc, "basis_document_type"), name


def _basis_values(doc, *fields):
    doctype, name = _basis(doc)
    if not doctype or not frappe.db.exists(doctype, name):
        return {}
    meta = frappe.get_meta(doctype)
    fields = [f for f in fields if meta.has_field(f) or f in ("owner", "name")]
    return frappe.db.get_value(doctype, name, fields, as_dict=True) or {}


def _moment(doc):
    date = str(_get(doc, "posting_date") or frappe.utils.nowdate())[:10]
    time = str(_get(doc, "posting_time") or "23:59:59")
    return date, time


# ---------------------------------------------------------------- on create / on copy


@on_create(DOCTYPE)
def on_create_issue_order(doc):
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    basis = _basis_values(doc, "organization", "warehouse", "counterparty")
    if basis.get("organization"):
        _set(doc, "organization", basis["organization"])
    elif not _get(doc, "organization"):
        _set(doc, "organization", _user_default("organization"))
    if basis.get("warehouse"):
        _set(doc, "warehouse", basis["warehouse"])
    elif not _get(doc, "warehouse"):
        _set(doc, "warehouse", _user_default("warehouse"))
    if basis.get("counterparty"):
        _set(doc, "counterparty", basis["counterparty"])
    if not _get(doc, "responsible"):
        employee = frappe.db.get_value(
            "Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name"
        )
        _set(doc, "responsible", employee)
    _set(doc, "owner", frappe.session.user)


@on_copy(DOCTYPE)
def on_copy_issue_order(doc, source):
    # the basis stays, the rows are filled again by the user or by A25
    _set(doc, "name", None)
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set_rows(doc, TABLE, [])
    _set_rows(doc, SERIAL_TABLE, [])


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = _get(doc, "organization")
    basis = _basis_values(doc, "organization")
    if _get(doc, "basis_document") and basis.get("organization") != organization:
        _set(doc, "basis_document", None)
    warehouse = _get(doc, "warehouse")
    if warehouse and not frappe.has_permission("Business Unit", "read", doc=warehouse):
        _set(doc, "warehouse", None)


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    warehouse = _get(doc, "warehouse")
    for line in _rows(doc):
        bin_ = _get(line, "bin")
        if bin_ and frappe.db.get_value("Storage Bin", bin_, "warehouse") != warehouse:
            _set(line, "bin", None)
    basis = _basis_values(doc, "warehouse")
    if _get(doc, "basis_document") and basis.get("warehouse") != warehouse:
        _set(doc, "basis_document", None)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    """Bin balances of the rows are read again on the moment of the document."""
    for line in _rows(doc):
        if _get(line, "item") and not _get(line, "bin"):
            _set(line, "bin", pick_bin(doc, line))


@on_change(DOCTYPE, "basis_document")
def on_change_basis_document(doc, row=None):
    basis = _basis_values(doc, "counterparty")
    if basis.get("counterparty"):
        _set(doc, "counterparty", basis["counterparty"])
    if _get(doc, "basis_document") and not _rows(doc):
        fill_by_basis(doc)


def field_state(doc, field):
    """Availability of a header field for the form: {"read_only": bool, "hidden": bool}."""
    read_only = hidden = False
    if field == "warehouse":
        read_only = bool(_get(doc, "basis_document"))
    elif field in ("counterparty", "owner", "name"):
        read_only = True
    elif field == "organization":
        from hivefirm.company.settings import is_enabled

        hidden = not is_enabled("use_multiple_organizations")
    return {"read_only": read_only, "hidden": hidden}


# ---------------------------------------------------------------- A25


def _shipping_balance(doc):
    """Balance of «Stock To Ship» for the basis by (item, item_variant, batch): {key: qty}, only positive ones."""
    doctype, name = _basis(doc)
    rows = frappe.get_all(
        TO_SHIP,
        filters={
            "basis_document_type": doctype,
            "basis_document": name,
            "warehouse": _get(doc, "warehouse"),
        },
        fields=["item", "item_variant", "batch", "qty"],
        order_by="posting_date asc, posting_time asc, creation asc",
    )
    balance = {}
    for r in rows:
        key = (r.get("item"), r.get("item_variant") or None, r.get("batch") or None)
        balance[key] = balance.get(key, 0.0) + flt(r.get("qty"))
    return {k: v for k, v in balance.items() if v > 0}


def _bin_balances(doc, line):
    """Balances of the bins of the warehouse for the item of the row up to the moment of the document: {bin: qty}."""
    date, time = _moment(doc)
    filters = {
        "warehouse": _get(doc, "warehouse"),
        "item": _get(line, "item"),
        "posting_date": ["<=", date],
    }
    for field in ("item_variant", "batch"):
        if _get(line, field):
            filters[field] = _get(line, field)
    balances = {}
    for r in frappe.get_all(IN_WAREHOUSES, filters=filters, fields=["bin", "qty", "posting_date", "posting_time"]):
        if str(r.get("posting_date"))[:10] == date and str(r.get("posting_time") or "") > time:
            continue
        if r.get("bin"):
            balances[r["bin"]] = balances.get(r["bin"], 0.0) + flt(r.get("qty"))
    return {b: q for b, q in balances.items() if q > 0}


def pick_bin(doc, line):
    """The only bin with a balance of the item, else the bin with the largest balance (decision of the document)."""
    balances = _bin_balances(doc, line)
    if not balances:
        return None
    # ties are resolved by the name of the bin to keep the choice stable
    return sorted(balances.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def _basis_serials(doc):
    """Serial numbers of the basis document: [(serial_number, item)]."""
    doctype, name = _basis(doc)
    if not doctype or not frappe.db.exists(doctype, name):
        return []
    meta = frappe.get_meta(doctype)
    table = next((f.fieldname for f in meta.get_table_fields() if f.fieldname == SERIAL_TABLE), None)
    if not table:
        return []
    return [r.get("serial_number") for r in (frappe.get_doc(doctype, name).get(table) or []) if r.get("serial_number")]


def _serial_in_stock(serial_number, warehouse):
    last = frappe.get_all(
        SERIALS,
        filters={"serial_number": serial_number},
        fields=["state", "warehouse"],
        order_by="posting_date desc, posting_time desc, creation desc",
        limit=1,
    )
    return bool(last) and last[0].get("state") == "in_stock" and last[0].get("warehouse") == warehouse


def fill_by_basis(doc):
    """A25: the rows are the balance of «Stock To Ship» of the basis; serial numbers of the basis that are in stock."""
    balance = _shipping_balance(doc)
    rows = []
    for (item, variant, batch), qty in balance.items():
        line = {
            "item": item,
            "item_variant": variant,
            "batch": batch,
            "qty": qty,
            "expected_qty": qty,
            "conversion_factor": 1,
            "uom_doctype": "UOM",
            "uom": frappe.db.get_value("Item", item, "stock_uom"),
        }
        line["bin"] = pick_bin(doc, line)
        rows.append(line)
    _set_rows(doc, TABLE, rows)
    warehouse = _get(doc, "warehouse")
    serials = [sn for sn in _basis_serials(doc) if _serial_in_stock(sn, warehouse)]
    items = {r["item"]: i + 1 for i, r in enumerate(rows)}
    serial_rows = []
    for sn in serials:
        item = frappe.db.get_value("Serial Number", sn, "item")
        serial_rows.append({"serial_number": sn, "inventory_row": items.get(item)})
    _set_rows(doc, SERIAL_TABLE, serial_rows)
    return rows


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_issue_order_totals(doc):
    rows = _rows(doc)
    _set(doc, "rows_count", len(rows))
    _set(
        doc,
        "total_base_qty",
        sum(flt(_get(r, "qty")) * (flt(_get(r, "conversion_factor")) or 1) for r in rows),
    )
