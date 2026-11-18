# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Stock Count: behaviour of the header — creation, copy, organization, warehouse, date, count period, totals (SKL-021).

Source: docs/склад/інвентаризація-запасів.md (Поведінка полів › Шапка).
The rows and algorithms А19–А21 (SKL-022) are at the end of the file, the checks are SKL-023.
"""

import frappe

from hivefirm.core import forms
from hivefirm.core.forms import confirm, on_change, on_copy, on_create, totals
from hivefirm.inventory import stock_queries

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


# ---------------------------------------------------------------- rows «Запаси» and algorithms А19–А21 (SKL-022)
# Source: docs/склад/інвентаризація-запасів.md (Алгоритми А19–А21, Поведінка полів › ТЧ «Запаси»).

CONFIRM_FILL = "Табличну частину буде перезаповнено. Продовжити?"
MANUAL_ACCOUNTING_QTY = "Облікову кількість змінюють лише команди «Заповнити за обліком» і «Оновити за обліком»"
QTY_PRECISION = 3


def _set(row, field, value):
    if hasattr(row, "set") and callable(row.set):
        row.set(field, value)
    elif isinstance(row, dict):
        row[field] = value
    else:
        setattr(row, field, value)


def _num(row, field, default=0.0):
    return float(_get(row, field, default) or default)


def _document(doc):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict) and not isinstance(doc, frappe.model.document.Document):
        doc = frappe.get_doc(doc)
    return doc


def _append_row(doc, values):
    if hasattr(doc, "append"):
        return doc.append(TABLE, values)
    row = dict(values)
    doc.setdefault(TABLE, []).append(row)
    return row


def _renumber(doc):
    for number, row in enumerate(_rows(doc), 1):
        _set(row, "idx", number)


def _day(doc):
    return _get(doc, "posting_date") or frappe.utils.today()


def _base_uom(item):
    return frappe.db.get_value("Item", item, "stock_uom") if item else None


def _factor(row):
    """The factor of the unit of the row from the catalog; the base unit (doctype UOM) has 1."""
    if _get(row, "uom_doctype") == "Item UOM" and _get(row, "uom"):
        return float(frappe.db.get_value("Item UOM", _get(row, "uom"), "conversion_factor") or 1)
    return 1.0


def recalc_row(row):
    """А20: deviation_qty = actual_qty − accounting_qty; deviation_amount = round(deviation_qty × unit_cost, 2)."""
    deviation = round(_num(row, "actual_qty") - _num(row, "accounting_qty"), QTY_PRECISION)
    _set(row, "deviation_qty", deviation)
    _set(row, "deviation_amount", round(deviation * _num(row, "unit_cost"), 2))


def recalc_rows(doc):
    """А20 for every row, then the totals."""
    for row in _rows(doc):
        recalc_row(row)
    calc_stock_count_totals(doc)


def _row_balance(doc, row):
    """Balance of the position of the row in the base unit; the bin narrows it only when it is filled."""
    return stock_queries.item_balance(
        _get(doc, "organization"),
        _get(doc, "warehouse"),
        _get(row, "item"),
        _get(row, "item_variant") or None,
        _get(row, "batch") or None,
        _get(row, "bin") or None,
        _day(doc),
    )


def _position_cost(doc, item, item_variant=None, batch=None):
    """Average cost of the balance of the position in the base unit; without a balance — the last purchase price, else 0."""
    cost = stock_queries.position_average_cost(
        _get(doc, "organization"), _get(doc, "warehouse"), item, item_variant, batch, _day(doc)
    )
    return cost if cost > 0 else stock_queries.last_purchase_cost(item, _day(doc))


def _read_row_balance(doc, row):
    """accounting_qty of the row in the unit of the row."""
    factor = _num(row, "conversion_factor", 1.0)
    _set(row, "accounting_qty", round(_row_balance(doc, row) / factor, QTY_PRECISION))


def _read_row_cost(doc, row):
    """unit_cost of the row in the unit of the row."""
    cost = _position_cost(doc, _get(row, "item"), _get(row, "item_variant") or None, _get(row, "batch") or None)
    _set(row, "unit_cost", round(cost * _num(row, "conversion_factor", 1.0), 2))


def _confirmed(confirmed):
    if isinstance(confirmed, str):
        confirmed = frappe.parse_json(confirmed)
    return confirmed or []


@frappe.whitelist()
def fill_by_balances(doc, actual_equals_accounting=True, confirmed=None):
    """А19 «Заповнити за обліком»: a row for every non-zero balance of the warehouse; asks to confirm over filled rows."""
    doc = _document(doc)
    if isinstance(actual_equals_accounting, str):
        actual_equals_accounting = actual_equals_accounting.lower() not in ("0", "false", "")
    previous = forms._CONFIRMED_CONTEXT
    forms._CONFIRMED_CONTEXT = _confirmed(confirmed) or (previous or [])
    try:
        if _rows(doc):
            confirm(CONFIRM_FILL, key="fill_by_balances")
    finally:
        forms._CONFIRMED_CONTEXT = previous
    organization, warehouse, day = _get(doc, "organization"), _get(doc, "warehouse"), _day(doc)
    doc.set(TABLE, [])
    costs = {}
    for bin, item, variant, batch, qty in stock_queries.balances_by_position(organization, warehouse, day):
        if qty <= 0:
            continue
        key = (item, variant, batch)
        if key not in costs:
            costs[key] = _position_cost(doc, item, variant or None, batch or None)
        row = _append_row(
            doc,
            {
                "item": item,
                "item_variant": variant or None,
                "batch": batch or None,
                "bin": bin or None,
                "uom_doctype": "UOM",
                "uom": _base_uom(item),
                "conversion_factor": 1,
                "accounting_qty": round(qty, QTY_PRECISION),
                "actual_qty": round(qty, QTY_PRECISION) if actual_equals_accounting else 0,
                "unit_cost": round(costs[key], 2),
            },
        )
        recalc_row(row)
    _renumber(doc)
    calc_stock_count_totals(doc)
    doc.stale_balances = False
    return doc


@frappe.whitelist()
def refresh_balances(doc):
    """А21 «Оновити за обліком»: accounting_qty is read again at the moment of the document, actual_qty stays."""
    doc = _document(doc)
    for row in _rows(doc):
        _read_row_balance(doc, row)
        recalc_row(row)
    calc_stock_count_totals(doc)
    doc.stale_balances = False
    return doc


def fill_row_by_item(doc, row):
    """The row after the choice of an item: the base unit, the balance of the item, nothing counted yet, the cost."""
    item = _get(row, "item")
    for field in ("item_variant", "batch", "bin"):
        _set(row, field, None)
    _set(row, "uom_doctype", "UOM")
    _set(row, "uom", _base_uom(item))
    _set(row, "conversion_factor", 1)
    _set(row, "actual_qty", 0)
    _read_row_balance(doc, row)
    _read_row_cost(doc, row)
    recalc_row(row)


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is None:
        return
    fill_row_by_item(doc, row)
    calc_stock_count_totals(doc)


@on_change(DOCTYPE, "inventory.item_variant")
@on_change(DOCTYPE, "inventory.batch")
def on_change_variant_or_batch(doc, row=None):
    """The balance and the cost of the new position are read."""
    if row is None:
        return
    _read_row_balance(doc, row)
    _read_row_cost(doc, row)
    recalc_row(row)
    calc_stock_count_totals(doc)


@on_change(DOCTYPE, "inventory.bin")
def on_change_bin(doc, row=None):
    """Only the balance depends on the bin; the cost is of the position."""
    if row is None:
        return
    _read_row_balance(doc, row)
    recalc_row(row)
    calc_stock_count_totals(doc)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    """The factor comes from the catalog; the quantities are scaled by k_old / k_new, the cost by k_new / k_old."""
    if row is None:
        return
    old = _num(row, "conversion_factor", 1.0)
    new = _factor(row)
    _set(row, "conversion_factor", new)
    if new and old != new:
        _set(row, "accounting_qty", round(_num(row, "accounting_qty") * old / new, QTY_PRECISION))
        _set(row, "actual_qty", round(_num(row, "actual_qty") * old / new, QTY_PRECISION))
        _set(row, "unit_cost", round(_num(row, "unit_cost") * new / old, 2))
    recalc_row(row)
    calc_stock_count_totals(doc)


@on_change(DOCTYPE, "inventory.accounting_qty")
def on_change_accounting_qty(doc, row=None):
    """A manual edit is forbidden: the commands set the value and do not call this handler."""
    frappe.throw(MANUAL_ACCOUNTING_QTY)


@on_change(DOCTYPE, "inventory.actual_qty")
def on_change_actual_qty(doc, row=None):
    if row is None:
        return
    recalc_row(row)
    calc_stock_count_totals(doc)


def scan(doc, barcode):
    """Scanner: a found position gets actual_qty += 1; an unknown one is added with accounting_qty = its balance."""
    found = frappe.db.get_value(
        "Item Barcode", {"barcode": barcode}, ["item", "item_variant", "batch", "uom"], as_dict=True
    )
    if not found:
        frappe.throw(f"Штрихкод „{barcode}“ не знайдено")
    variant, batch = found.item_variant or None, found.batch or None
    for row in _rows(doc):
        if (
            _get(row, "item") == found.item
            and (_get(row, "item_variant") or None) == variant
            and (_get(row, "batch") or None) == batch
        ):
            _set(row, "actual_qty", round(_num(row, "actual_qty") + 1, QTY_PRECISION))
            recalc_row(row)
            calc_stock_count_totals(doc)
            return row
    row = _append_row(doc, {"item": found.item})
    fill_row_by_item(doc, row)
    if variant or batch:
        _set(row, "item_variant", variant)
        _set(row, "batch", batch)
        _read_row_balance(doc, row)
        _read_row_cost(doc, row)
    if found.uom and found.uom != _get(row, "uom") and frappe.db.exists("Item UOM", found.uom):
        _set(row, "uom_doctype", "Item UOM")
        _set(row, "uom", found.uom)
        on_change_uom(doc, row)
    _set(row, "actual_qty", 1)
    recalc_row(row)
    _renumber(doc)
    calc_stock_count_totals(doc)
    return row


def visible_rows(doc, only_deviations=False):
    """Display mode «Лише відхилення»: the rows with deviation_qty ≠ 0; the data are not changed."""
    rows = _rows(doc)
    if not only_deviations:
        return rows
    return [row for row in rows if abs(_num(row, "deviation_qty")) > 1e-9]
