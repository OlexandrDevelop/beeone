# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Stock Surplus: behaviour of the header — creation, copy, kind, date, organization, warehouse, stock count, totals (SKL-029).

Source: docs/склад/оприбуткування-запасів.md (Поведінка полів › Шапка), алгоритми А17, А18.
The rows are SKL-030, the checks are SKL-031.
"""

import frappe

from hivefirm.core.choice import choice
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


def _doc_date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _register_filters(doc, row, with_warehouse):
    conditions = ["item = %s", "posting_date <= %s"]
    values = [row.get("item"), _doc_date(doc)]
    fields = [("item_variant", row.get("item_variant")), ("batch", row.get("batch"))]
    if with_warehouse:
        fields.append(("warehouse", doc.get("warehouse")))
    for field, value in fields:
        if value:
            conditions.append(f"{field} = %s")
            values.append(value)
    return " and ".join(conditions), values


def _average_cost(doc, row):
    """А17 (1): amount / qty of the balance of the item on the warehouse in the register «Stock», per base unit; None if balance <= 0."""
    where, values = _register_filters(doc, row, True)
    result = frappe.db.sql(
        "select coalesce(sum(case when direction = 'receipt' then qty else -qty end), 0), "
        "coalesce(sum(case when direction = 'receipt' then amount else -amount end), 0) "
        f"from `tabStock` where {where}",
        values,
    )
    qty, amount = (float(result[0][0]), float(result[0][1])) if result else (0.0, 0.0)
    return amount / qty if qty > 0 else None


def _last_purchase_price(doc, row):
    """А17 (2): amount / qty of the last receipt of the Purchases Register per base unit; None when there is none."""
    where, values = _register_filters(doc, row, False)
    found = frappe.db.sql(
        f"select qty, amount from `tabPurchases Register` where direction = 'receipt' and qty > 0 and {where} "
        "order by posting_date desc, posting_time desc, creation desc limit 1",
        values,
    )
    return float(found[0][1] or 0) / float(found[0][0]) if found else None


def surplus_price(doc, row):
    """А17: the price per unit of the row, (price_base × conversion_factor); (price, found), found False means 0 highlighted."""
    if not row.get("item"):
        return 0.0, False
    base = _average_cost(doc, row)
    if base is None:
        base = _last_purchase_price(doc, row)
    if base is None:
        return 0.0, False
    return round(base * (float(row.get("conversion_factor") or 1) or 1), 2), True


def cost_price(doc, row):
    """The price of А17 only when it was found (None otherwise); kept for the stock count filling (А18)."""
    price, found = surplus_price(doc, row)
    return price if found else None


def _recalculate_row(doc, row):
    price, found = surplus_price(doc, row)
    row.price = price
    row.price_missing = 0 if found else 1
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


# ---------------------------------------------------------------- rows «Запаси» and «Серійні номери» (SKL-030)
# Source: docs/склад/оприбуткування-запасів.md (Алгоритм А17, Поведінка полів › ТЧ «Запаси», ТЧ «Серійні номери»).

SERIALS = "serial_numbers"
STOCK_ITEM_TYPES = ("stock",)
PRICE_EDITOR_ROLE = "Warehouse Price Editor"
NO_PRICE_RIGHT = "Немає права «Зміна цін у документах складу»"


def _get(row, field, default=None):
    value = row.get(field) if hasattr(row, "get") else getattr(row, field, default)
    return default if value is None else value


def _set(row, field, value):
    if hasattr(row, "set") and callable(row.set):
        row.set(field, value)
    elif isinstance(row, dict):
        row[field] = value
    else:
        setattr(row, field, value)


def _main_bin(warehouse):
    if not warehouse:
        return None
    found = frappe.get_all(
        "Storage Bin",
        filters={"warehouse": warehouse, "is_default": 1, "deletion_mark": 0},
        pluck="name",
        limit_page_length=1,
    )
    return found[0] if found else None


def _recalc_row(doc, row):
    """The price is kept; amount = round(qty × price, 2) and the document total follow."""
    _set(row, "amount", round(_num(row, "qty") * _num(row, "price"), 2))
    calc_stock_surplus_totals(doc)


def _reprice(doc, row):
    _recalculate_row(doc, row)
    calc_stock_surplus_totals(doc)


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is None:
        return
    item = _get(row, "item")
    stock_uom = frappe.db.get_value("Item", item, "stock_uom") if item else None
    for field in ("item_variant", "batch", "bin"):
        _set(row, field, None)
    if stock_uom:
        _set(row, "uom_doctype", "UOM")
        _set(row, "uom", stock_uom)
    _set(row, "conversion_factor", 1)
    _set(row, "qty", 1)
    # an empty batch stays empty: the new one is created at posting (date of the document)
    _set(row, "bin", _main_bin(doc.get("warehouse")))
    _reprice(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is not None:
        _reprice(doc, row)


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is None:
        return
    _recalc_row(doc, row)
    hint = serial_count_hint(doc, row)
    if hint:
        frappe.response["serial_count_mismatch"] = hint
        frappe.msgprint(
            f"Кількість серійних номерів ({hint['entered']}) має збігатися з кількістю {hint['needed']:g} у рядку {hint['rows'][0]}",
            indicator="orange",
        )


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    """The factor comes from the catalog of the item units; the price follows proportionally (price × k_new / k_old)."""
    if row is None:
        return
    old = _num(row, "conversion_factor") or 1.0
    factor = 1.0
    if _get(row, "uom_doctype") == "Item UOM" and _get(row, "uom"):
        factor = float(frappe.db.get_value("Item UOM", row.uom, "conversion_factor") or 1)
    _set(row, "conversion_factor", factor)
    _set(row, "price", round(_num(row, "price") * factor / old, 2))
    _recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    if row is None:
        return
    if PRICE_EDITOR_ROLE not in frappe.get_roles():
        frappe.throw(NO_PRICE_RIGHT, exc=frappe.PermissionError)
    _set(row, "price_manual", 1)
    _set(row, "price_missing", 0)
    _recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.amount")
def on_change_amount(doc, row=None):
    """A manual amount gives price = round(amount / qty, 2); at qty 0 the price stays."""
    if row is None:
        return
    qty = _num(row, "qty")
    if qty:
        _set(row, "price", round(_num(row, "amount") / qty, 2))
    calc_stock_surplus_totals(doc)


# ---------------------------------------------------------------- serial numbers


def _serial_items(doc):
    return {r.get("item") for r in _rows(doc) if r.get("item")}


def _row_uses_serials(row):
    item = _get(row, "item")
    return bool(item and frappe.db.get_value("Item", item, "use_serial_numbers"))


def serial_count_hint(doc, row):
    """{rows: [n], entered, needed} when the entered numbers of the row differ from qty × conversion_factor, else None."""
    number = _get(row, "idx")
    entered = sum(1 for s in doc.get(SERIALS) or [] if _get(s, "inventory_row") == number)
    if not entered:
        return None
    needed = _num(row, "qty") * (_num(row, "conversion_factor") or 1.0)
    if abs(entered - needed) <= 1e-9:
        return None
    return {"rows": [number], "entered": entered, "needed": int(needed) if float(needed).is_integer() else needed}


def add_serials(doc, row, text):
    """Pastes a list of numbers (split by a new line or a comma) into the serial table for the row number `row`."""
    number = int(row)
    target = next((r for r in _rows(doc) if _get(r, "idx") == number), None)
    if target is None or not _row_uses_serials(target):
        frappe.throw(f"Рядок {number} не має серійного обліку")
    added = []
    for part in str(text or "").replace(",", "\n").splitlines():
        value = part.strip()
        if value:
            added.append(doc.append(SERIALS, {"inventory_row": number, "serial_text": value}))
    return added


def validate_serial_rows(doc):
    """inventory_row refers only to the rows with the serial accounting."""
    by_idx = {_get(r, "idx"): r for r in _rows(doc)}
    for serial in doc.get(SERIALS) or []:
        number = _get(serial, "inventory_row")
        target = by_idx.get(number)
        if target is None or not _row_uses_serials(target):
            frappe.throw(f"Рядок {number} не має серійного обліку")


# ---------------------------------------------------------------- choices and visibility


@choice(DOCTYPE, "inventory.item")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(STOCK_ITEM_TYPES)]}


@choice(DOCTYPE, "serial_numbers.inventory_row")
def serial_row_choice(doc, row=None):
    return {"idx": ["in", [r.get("idx") for r in _rows(doc) if _row_uses_serials(r)] or [0]]}


def column_state(doc, column):
    """Availability of a column of «Запаси»: {"read_only": bool, "hidden": bool}."""
    from hivefirm.company.settings import is_enabled

    read_only = hidden = False
    if column in ("idx", "price_missing"):
        read_only = True
    elif column == "item_variant":
        hidden = not is_enabled("use_item_variants")
    elif column == "batch":
        hidden = not is_enabled("use_batches")
    elif column == "bin":
        hidden = not is_enabled("use_storage_bins") or not frappe.db.get_value(
            "Business Unit", doc.get("warehouse"), "use_bins"
        )
    elif column in ("uom", "conversion_factor"):
        hidden = not is_enabled("use_multiple_uom")
    elif column == "price":
        read_only = PRICE_EDITOR_ROLE not in frappe.get_roles()
    return {"read_only": read_only, "hidden": hidden}
