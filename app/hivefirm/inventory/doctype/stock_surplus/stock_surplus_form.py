# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Stock Surplus: behaviour of the header — creation, copy, kind, date, organization, warehouse, stock count, totals (SKL-029).

Source: docs/склад/оприбуткування-запасів.md (Поведінка полів › Шапка), алгоритми А17, А18.
The rows are SKL-030, the checks are SKL-031.
"""

import frappe

from hivefirm.core.forms import confirm, on_change, on_copy, on_create, totals

DOCTYPE = "Stock Surplus"
TABLE = "inventory"

# decision of the document: the default income item of the kind «surplus»
SURPLUS_INCOME_ITEM_TITLE = "Надлишки запасів"

CONFIRM_DATE = "Дата змінилася. Перерахувати ціни?"
CONFIRM_STOCK_COUNT = "Заповнити за інвентаризацією?"


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _setting(name):
    from hivefirm.company.settings import get_setting

    return get_setting(name)


def _current_employee():
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name")


def _surplus_income_item():
    found = frappe.get_all(
        "Income Expense Item",
        filters={"title": SURPLUS_INCOME_ITEM_TITLE, "item_kind": "income", "is_group": 0, "deletion_mark": 0},
        pluck="name",
        limit_page_length=1,
    )
    return found[0] if found else None


def _default_income_item(kind):
    return _surplus_income_item() if kind == "surplus" else None


def _num(row, field):
    return float(row.get(field) or 0)


def _bin_warehouse(bin_name):
    return frappe.db.get_value("Storage Bin", bin_name, "warehouse")


# ---------------------------------------------------------------- А17


def cost_price(doc, row):
    """А17 (1): the average cost of the balance of the item in the register of cost layers up to the date of the document,
    per unit of the row. None when the balance is not positive (the purchase register and 0 are the row's SKL-030 part)."""
    item = row.get("item")
    if not item:
        return None
    conditions = ["item = %s", "posting_date <= %s"]
    values = [item, str(doc.get("posting_date") or frappe.utils.today())[:10]]
    for field, value in (("organization", doc.get("organization")), ("item_variant", row.get("item_variant")), ("batch", row.get("batch"))):
        if value:
            conditions.append(f"{field} = %s")
            values.append(value)
    result = frappe.db.sql(
        "select coalesce(sum(case when direction = 'receipt' then qty else -qty end), 0), "
        "coalesce(sum(case when direction = 'receipt' then amount else -amount end), 0) "
        f"from `tabStock Cost Layer` where {' and '.join(conditions)}",
        values,
    )
    qty, amount = (float(result[0][0]), float(result[0][1])) if result else (0.0, 0.0)
    if qty <= 0:
        return None
    return round(amount / qty * (float(row.get("conversion_factor") or 1) or 1), 2)


def _recalculate_row(doc, row):
    price = cost_price(doc, row)
    row.price = price if price is not None else 0.0
    row.amount = round(_num(row, "qty") * _num(row, "price"), 2)


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_stock_surplus(doc):
    based_on_count = doc.get("stock_count")
    doc.name = None
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.operation_kind = "other"
    doc.organization = _user_default("organization") or _setting("default_organization")
    doc.warehouse = _user_default("warehouse") or _setting("default_warehouse")
    doc.department = _user_default("department") or _setting("default_department")
    doc.business_line = _setting("default_business_line")
    doc.income_item = None
    doc.responsible = _current_employee()
    doc.owner = frappe.session.user
    if based_on_count:
        # SKL-033: entered on the basis of a stock count
        doc.operation_kind = "surplus"
        doc.income_item = _surplus_income_item()


@on_copy(DOCTYPE)
def on_copy_stock_surplus(doc, source):
    # the number is assigned at the first save; the kind and the income item come from the original
    doc.name = None
    doc.operation_kind = source.get("operation_kind")
    doc.income_item = source.get("income_item")
    doc.stock_count = None


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    doc.income_item = _default_income_item(doc.get("operation_kind"))


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    """The rows with an auto-determined cost are repriced on the new date; the rows with a manual price are kept."""
    auto = [r for r in _rows(doc) if not r.get("price_manual")]
    if not auto:
        return
    confirm(CONFIRM_DATE, key="recalculate_prices")
    for r in auto:
        _recalculate_row(doc, r)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The warehouse the user has no rights to is cleared (RLS of the Business Unit); so are the bins of the rows."""
    warehouse = doc.get("warehouse")
    if warehouse and not frappe.has_permission("Business Unit", "read", warehouse):
        doc.warehouse = None
        for r in _rows(doc):
            r.bin = None


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    for r in _rows(doc):
        if r.get("bin") and _bin_warehouse(r.bin) != doc.get("warehouse"):
            r.bin = None


@on_change(DOCTYPE, "stock_count")
def on_change_stock_count(doc, row=None):
    """The warehouse, organization and department come from the stock count; an empty table may be filled by А18."""
    count = doc.get("stock_count")
    if not count:
        return
    values = frappe.db.get_value("Stock Count", count, ["organization", "warehouse", "department"], as_dict=True)
    if not values:
        return
    empty = not _rows(doc)
    if empty:
        confirm(CONFIRM_STOCK_COUNT, key="fill_by_stock_count")
    for field in ("organization", "warehouse", "department"):
        if values.get(field):
            doc.set(field, values[field])
    if empty:
        _fill_by_stock_count(doc, count)


def _fill_by_stock_count(doc, count):
    """А18: the rows with a surplus (actual_qty > accounting_qty), qty = the difference in the unit of the row, price — А17."""
    source_rows = frappe.get_all(
        "Stock Count Item",
        filters={"parent": count, "parenttype": "Stock Count"},
        fields=["item", "item_variant", "batch", "bin", "uom_doctype", "uom", "conversion_factor", "accounting_qty", "actual_qty"],
        order_by="idx asc",
    )
    for src in source_rows:
        diff = float(src.actual_qty or 0) - float(src.accounting_qty or 0)
        if diff <= 0:
            continue
        row = doc.append(
            TABLE,
            {
                "item": src.item,
                "item_variant": src.item_variant,
                "batch": src.batch,
                "bin": src.bin,
                "uom_doctype": src.uom_doctype,
                "uom": src.uom,
                "conversion_factor": src.conversion_factor or 1,
                "qty": diff,
            },
        )
        _recalculate_row(doc, row)


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_stock_surplus_totals(doc):
    doc.document_amount = round(sum(_num(r, "amount") for r in _rows(doc)), 2)


# ---------------------------------------------------------------- visibility


def field_state(doc, field):
    """Availability of a header field: {"read_only": bool, "hidden": bool}."""
    hidden = read_only = False
    if field == "department":
        hidden = frappe.db.count("Business Unit", {"unit_type": "department", "is_group": 0, "deletion_mark": 0}) <= 1
    elif field in ("name", "owner", "document_amount"):
        read_only = True
    return {"read_only": read_only, "hidden": hidden}
