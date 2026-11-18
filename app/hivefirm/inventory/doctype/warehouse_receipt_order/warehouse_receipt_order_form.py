# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Warehouse Receipt Order: behaviour of the header — creation, copy, organization, warehouse, basis, totals (SKL-060)
and the algorithm А24 «Заповнення за підставою».

Source: docs/склад/прибутковий-ордер.md (Алгоритми А24; Поведінка полів › Шапка; Підсумки документа).
The rows are SKL-061, the checks are SKL-062.
"""

import frappe

from hivefirm.core.forms import on_change, on_copy, on_create, totals

DOCTYPE = "Warehouse Receipt Order"
TABLE = "inventory"
SERIALS = "serial_numbers"
REGISTER = "Stock To Receive"

# the warehouse that receives the goods is a different field in the basis documents
BASIS_WAREHOUSE_FIELD = {"Stock Transfer": "warehouse_to"}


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


def _basis_value(doc, field):
    """A header value of the basis document; None when there is no basis or the field is absent."""
    doctype, name = _get(doc, "basis_doctype"), _get(doc, "basis_document")
    if not (doctype and name) or not frappe.db.exists(doctype, name):
        return None
    if not frappe.get_meta(doctype).has_field(field):
        return None
    return frappe.db.get_value(doctype, name, field)


def _basis_warehouse(doc):
    doctype = _get(doc, "basis_doctype")
    return _basis_value(doc, BASIS_WAREHOUSE_FIELD.get(doctype, "warehouse"))


def _is_order_warehouse(warehouse):
    return bool(warehouse and frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


def _default_bin(warehouse):
    """The default bin of a warehouse that keeps address storage; None otherwise."""
    if not warehouse or not frappe.db.get_value("Business Unit", warehouse, "use_bins"):
        return None
    return frappe.db.get_value("Storage Bin", {"warehouse": warehouse, "is_default": 1, "deletion_mark": 0}, "name")


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_warehouse_receipt_order(doc):
    doc.name = None
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    has_basis = bool(_get(doc, "basis_doctype") and _get(doc, "basis_document"))
    if not has_basis:
        doc.basis_doctype = None
        doc.basis_document = None
    doc.organization = _basis_value(doc, "organization") or _user_default("organization") or _setting("default_organization")
    warehouse = _basis_warehouse(doc)
    if not warehouse:
        candidate = _user_default("warehouse") or _setting("default_warehouse")
        warehouse = candidate if _is_order_warehouse(candidate) else None
    doc.warehouse = warehouse
    doc.counterparty = _basis_value(doc, "counterparty")
    doc.responsible = _current_employee()
    doc.owner = frappe.session.user
    if has_basis and not _rows(doc):
        fill_by_basis(doc)


@on_copy(DOCTYPE)
def on_copy_warehouse_receipt_order(doc, source):
    # the number is assigned at the first save; the basis is kept, the rows are not: the expected remainder has changed
    doc.name = None
    doc.set(TABLE, [])
    doc.set(SERIALS, [])


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The basis and the warehouse of another organization are cleared."""
    organization = _get(doc, "organization")
    basis_org = _basis_value(doc, "organization")
    if basis_org and basis_org != organization:
        doc.basis_doctype = None
        doc.basis_document = None
    warehouse = _get(doc, "warehouse")
    if warehouse and not frappe.has_permission("Business Unit", "read", warehouse):
        doc.warehouse = None


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    """Bins that do not belong to the warehouse are cleared; so is a basis that concerns another warehouse."""
    warehouse = _get(doc, "warehouse")
    for item in _rows(doc):
        bin_ = _get(item, "bin")
        if bin_ and frappe.db.get_value("Storage Bin", bin_, "warehouse") != warehouse:
            item.bin = None
    basis_warehouse = _basis_warehouse(doc)
    if basis_warehouse and basis_warehouse != warehouse:
        doc.basis_doctype = None
        doc.basis_document = None
        doc.counterparty = None


@on_change(DOCTYPE, "basis_document")
def on_change_basis_document(doc, row=None):
    doc.counterparty = _basis_value(doc, "counterparty")
    if _get(doc, "basis_document") and not _rows(doc):
        fill_by_basis(doc)


# ---------------------------------------------------------------- А24


def _remainders(basis_document, warehouse):
    """{(item, item_variant, batch): remainder} of the register «Stock To Receive» for the basis, above zero."""
    from hivefirm.inventory.stock_queries import _conditions, _sum_by

    where, values = _conditions([("basis_document", basis_document), ("warehouse", warehouse)])
    rows = _sum_by(REGISTER, ["item", "item_variant", "batch"], where, values)
    return {(item, variant or None, batch or None): qty for item, variant, batch, qty in rows if qty and qty > 0}


def _basis_rows(doc):
    doctype, name = _get(doc, "basis_doctype"), _get(doc, "basis_document")
    if not (doctype and name) or not frappe.db.exists(doctype, name):
        return []
    return list(frappe.get_doc(doctype, name).get(TABLE) or [])


def fill_by_basis(doc):
    """А24: the rows take the remainder of the expected receipt of the basis, in the base unit; serials come from the basis."""
    basis = _get(doc, "basis_document")
    warehouse = _get(doc, "warehouse") or _basis_warehouse(doc)
    doc.set(TABLE, [])
    doc.set(SERIALS, [])
    if not basis:
        return doc
    remainders = _remainders(basis, warehouse)
    bin_ = _default_bin(warehouse)
    row_of = {}
    for (item, variant, batch), qty in sorted(remainders.items(), key=lambda kv: tuple(str(p or "") for p in kv[0])):
        row = doc.append(
            TABLE,
            {
                "item": item,
                "item_variant": variant,
                "batch": batch,
                "bin": bin_,
                "qty": qty,
                "expected_qty": qty,
                "uom_doctype": "UOM",
                "uom": frappe.db.get_value("Item", item, "stock_uom"),
                "conversion_factor": 1,
            },
        )
        row_of[(item, variant, batch)] = row
    for idx, row in enumerate(_rows(doc), 1):
        row.idx = idx
    _transfer_serials(doc, row_of)
    return doc


def _basis_serials(doc):
    """[(basis row idx, serial number name)] typed into the basis document, when it has such a table."""
    doctype, name = _get(doc, "basis_doctype"), _get(doc, "basis_document")
    if not (doctype and name) or not frappe.db.exists(doctype, name):
        return []
    basis = frappe.get_doc(doctype, name)
    result = []
    for serial in basis.get(SERIALS) or []:
        value = serial.get("serial_number")
        if not value and serial.get("serial_text"):
            row = next((r for r in basis.get(TABLE) or [] if r.idx == serial.inventory_row), None)
            filters = {"serial_number": serial.serial_text}
            if row:
                filters["item"] = row.item
            value = frappe.db.get_value("Serial Number", filters, "name")
        if value:
            result.append((serial.inventory_row, value))
    return result


def _transfer_serials(doc, row_of):
    """Serials of the basis go to «Серійні номери» of the order, tied to the row of the same item, variant and batch."""
    basis_rows = {r.idx: r for r in _basis_rows(doc)}
    taken = {}
    for basis_idx, serial in _basis_serials(doc):
        source = basis_rows.get(basis_idx)
        if not source:
            continue
        target = row_of.get((source.item, source.get("item_variant") or None, source.get("batch") or None))
        if not target:
            continue
        if taken.get(target.idx, 0) >= int(target.qty):
            continue
        taken[target.idx] = taken.get(target.idx, 0) + 1
        doc.append(SERIALS, {"inventory_row": target.idx, "serial_number": serial})


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_warehouse_receipt_order_totals(doc):
    rows = _rows(doc)
    doc.rows_count = len(rows)
    doc.total_base_qty = round(
        sum(float(_get(r, "qty", 0) or 0) * float(_get(r, "conversion_factor", 1) or 1) for r in rows), 3
    )


# ---------------------------------------------------------------- availability


def field_state(doc, field):
    """Availability of a header field: {"read_only": bool, "hidden": bool}."""
    from hivefirm.company.settings import is_enabled

    read_only = hidden = False
    if field == "organization":
        hidden = not is_enabled("use_multiple_organizations")
    elif field == "warehouse":
        read_only = bool(_get(doc, "basis_document"))
    elif field in ("name", "owner", "counterparty", "rows_count", "total_base_qty"):
        read_only = True
    return {"read_only": read_only, "hidden": hidden}


def read_only_fields(doc):
    fields = ("name", "owner", "counterparty", "warehouse", "rows_count", "total_base_qty")
    return [f for f in fields if field_state(doc, f)["read_only"]]
