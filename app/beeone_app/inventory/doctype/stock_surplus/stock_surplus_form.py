# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Stock Surplus: behaviour of the header — creation, copy, kind, date, organization, warehouse, stock count, totals (SKL-029).

Source: docs/склад/оприбуткування-запасів.md (Поведінка полів › Шапка), алгоритми А17, А18.
The rows are SKL-030, the checks are SKL-031.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals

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
    from beeone_app.company.settings import get_setting

    return get_setting(name)


def _current_employee():
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name")


def _surplus_income_item():
    found = frappe.get_all(
        "Income Expense Item",
        filters={"predefined_id": "surplus_income", "item_kind": "income", "is_group": 0, "deletion_mark": 0},
        pluck="name",
        limit_page_length=1,
    )
    if found:
        return found[0]
    for title in (SURPLUS_INCOME_ITEM_TITLE, "Лишки при інвентаризації", "Лишки", "Надлишки"):
        found = frappe.get_all(
            "Income Expense Item",
            filters={"title": title, "item_kind": "income", "is_group": 0, "deletion_mark": 0},
            pluck="name",
            limit_page_length=1,
        )
        if found:
            return found[0]
    return None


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
        "select coalesce(sum(qty), 0), "
        "coalesce(sum(amount), 0) "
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
        values = frappe.db.get_value("Stock Count", based_on_count, ["organization", "warehouse", "department"], as_dict=True)
        if values:
            doc.organization = values.organization or doc.organization
            doc.warehouse = values.warehouse or doc.warehouse
            doc.department = values.department or doc.department
        if not _rows(doc):
            _fill_by_stock_count(doc, based_on_count)
            calc_stock_surplus_totals(doc)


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


NO_SURPLUS = "Немає надлишків для оприбуткування"
CONFIRM_REFILL = "Табличну частину буде перезаповнено за інвентаризацією. Продовжити?"


def check_count_basis(count):
    """А18 precondition: the stock count is posted and has a surplus row."""
    docstatus = frappe.db.get_value("Stock Count", count, "docstatus")
    if docstatus != 1:
        frappe.throw(f"Інвентаризацію „{count}“ не проведено")
    has_surplus = frappe.db.sql(
        "select 1 from `tabStock Count Item` where parent = %s and parenttype = 'Stock Count'"
        " and coalesce(actual_qty, 0) > coalesce(accounting_qty, 0) limit 1",
        count,
    )
    if not has_surplus:
        frappe.throw(NO_SURPLUS)


def fill_from_count(doc):
    """Command «Заповнити за інвентаризацією»: А18 for a document with `stock_count`; a non-empty table asks to confirm."""
    count = doc.get("stock_count")
    if not count:
        frappe.throw("Не вказано інвентаризацію")
    check_count_basis(count)
    if _rows(doc):
        confirm(CONFIRM_REFILL, key="refill_by_stock_count")
        doc.set(TABLE, [])
    _fill_by_stock_count(doc, count)
    calc_stock_surplus_totals(doc)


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
    for field in ("item_variant", "batch", "bin"):
        _set(row, field, None)
    if item:
        from beeone_app.products.platform import get_document_uom
        doc_uom = get_document_uom(item)
        _set(row, "uom_doctype", "UOM")
        _set(row, "uom_doctype", doc_uom["uom_doctype"])
        _set(row, "uom", doc_uom["uom"])
        _set(row, "conversion_factor", doc_uom["conversion_factor"])
    else:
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
    from beeone_app.company.settings import is_enabled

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


# ---------------------------------------------------------------- choices and checks (SKL-031)
# Source: docs/склад/оприбуткування-запасів.md (Поведінка полів › Обмеження вибору, Перевірки; Перевірки при записі і проведенні).

WAREHOUSE_TYPES = ("warehouse", "retail_store")
PERIOD_MESSAGE = "Дата документа в закритому періоді"
HEADER_LABELS = {
    "organization": "Організація",
    "warehouse": "Склад",
    "department": "Підрозділ",
    "income_item": "Стаття доходів",
    "business_line": "Напрям діяльності",
}
EPSILON = 1e-9


def _count_names_with_surplus(organization):
    """Posted stock counts of the organization that have at least one row with actual_qty > accounting_qty."""
    if not organization:
        return [""]
    names = frappe.db.sql(
        "select distinct c.name from `tabStock Count` c join `tabStock Count Item` i on i.parent = c.name "
        "where c.docstatus = 1 and c.organization = %s and i.actual_qty > i.accounting_qty",
        (organization,),
    )
    return [n[0] for n in names] or [""]


@choice(DOCTYPE, "warehouse", message="Структурна одиниця „{значення}“ не є складом")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", list(WAREHOUSE_TYPES)], "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "department", message="Структурна одиниця „{значення}“ не є підрозділом")
def department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "income_item", message="Стаття „{значення}“ не є статтею доходів")
def income_item_choice(doc, row=None):
    return {"item_kind": "income", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "business_line")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "stock_count", message="Інвентаризація „{значення}“ не можна обрати: вона не проведена, належить іншій організації або без надлишку")
def stock_count_choice(doc, row=None):
    return {"docstatus": 1, "organization": _get(doc, "organization") or "", "name": ["in", _count_names_with_surplus(_get(doc, "organization"))]}


@choice(DOCTYPE, "responsible")
def responsible_choice(doc, row=None):
    return {"state": ["!=", "dismissed"], "deletion_mark": 0}


def _owned_by_item(row):
    return {"item": _get(row, "item") or "", "disabled": 0}


@choice(DOCTYPE, "inventory.item_variant")
def item_variant_choice(doc, row=None):
    return _owned_by_item(row)


@choice(DOCTYPE, "inventory.batch")
def batch_choice(doc, row=None):
    return _owned_by_item(row)


@choice(DOCTYPE, "inventory.bin")
def bin_choice(doc, row=None):
    return {"warehouse": _get(doc, "warehouse") or "", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "inventory.uom")
def uom_choice(doc, row=None):
    # the base unit (doctype UOM) is not filtered; the units of the item are the records of Item UOM
    return {"item": _get(row, "item") or "", "disabled": 0}


def _title(doctype, name, field="title"):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name


def _item_title(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def _missing(column, no):
    frappe.throw(f"Не заповнено колонку „{column}“ у рядку {no} списку „Запаси“", frappe.MandatoryError)


def check_header(doc):
    """Checks on save of the header: required fields, types of the units, the income item, the stock count."""
    for field, label in HEADER_LABELS.items():
        if not _get(doc, field):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)
    warehouse = _get(doc, "warehouse")
    if frappe.db.get_value("Business Unit", warehouse, "unit_type") not in WAREHOUSE_TYPES:
        frappe.throw(f"Структурна одиниця „{_title('Business Unit', warehouse)}“ не є складом")
    department = _get(doc, "department")
    if frappe.db.get_value("Business Unit", department, "unit_type") != "department":
        frappe.throw(f"Структурна одиниця „{_title('Business Unit', department)}“ не є підрозділом")
    income_item = _get(doc, "income_item")
    if frappe.db.get_value("Income Expense Item", income_item, "item_kind") != "income":
        frappe.throw(f"Стаття „{_title('Income Expense Item', income_item)}“ не є статтею доходів")
    count = _get(doc, "stock_count")
    if count and frappe.db.get_value("Stock Count", count, "warehouse") != warehouse:
        frappe.throw(f"Інвентаризація „{count}“ належить іншому складу")


def _check_row_owner(doc, row, no):
    item = _get(row, "item")
    if not item:
        return
    if frappe.db.get_value("Item", item, "item_type") not in STOCK_ITEM_TYPES:
        frappe.throw(f"Номенклатура „{_item_title(item)}“ (рядок {no}) не є запасом")
    name = _item_title(item)
    variant, batch = _get(row, "item_variant"), _get(row, "batch")
    if variant and frappe.db.get_value("Item Variant", variant, "item") != item:
        frappe.throw(f"Характеристика „{_title('Item Variant', variant, 'variant_name')}“ не належить номенклатурі „{name}“ (рядок {no})")
    if batch and frappe.db.get_value("Item Batch", batch, "item") != item:
        frappe.throw(f"Партія „{_title('Item Batch', batch, 'batch_no')}“ не належить номенклатурі „{name}“ (рядок {no})")
    bin_ = _get(row, "bin")
    warehouse = _get(doc, "warehouse")
    if bin_ and _bin_warehouse(bin_) != warehouse:
        frappe.throw(f"Комірка „{_title('Storage Bin', bin_, 'code')}“ не належить складу „{_title('Business Unit', warehouse)}“ (рядок {no})")
    uom = _get(row, "uom")
    if uom and _get(row, "uom_doctype") == "Item UOM":
        if frappe.db.get_value("Item UOM", uom, "item") != item:
            frappe.throw(f"Одиниця „{_title('Item UOM', uom, 'uom_name')}“ не належить номенклатурі „{name}“ (рядок {no})")
    elif uom and uom != frappe.db.get_value("Item", item, "stock_uom"):
        frappe.throw(f"Одиниця „{uom}“ не належить номенклатурі „{name}“ (рядок {no})")


def check_rows(doc):
    """Checks on save of the rows: ownership of the references, price >= 0, amount = round(qty × price, 2)."""
    for no, row in enumerate(_rows(doc), 1):
        _check_row_owner(doc, row, no)
        if _num(row, "price") < 0:
            frappe.throw(f"Ціна в рядку {no} не може бути від'ємною")
        expected = round(_num(row, "qty") * _num(row, "price"), 2)
        # a manual amount gives price = round(amount / qty, 2), so the product may differ by half a cent per unit
        if abs(_num(row, "amount") - expected) > 0.005 * max(abs(_num(row, "qty")), 1.0) + EPSILON:
            frappe.throw(f"Сума в рядку {no} не дорівнює кількість × ціна")


def _stock_count_surplus(count):
    """{(item, item_variant, batch): surplus in base units} over the rows of the stock count with a surplus."""
    surplus = {}
    rows = frappe.get_all(
        "Stock Count Item",
        filters={"parent": count, "parenttype": "Stock Count"},
        fields=["item", "item_variant", "batch", "conversion_factor", "accounting_qty", "actual_qty"],
    )
    for r in rows:
        diff = (float(r.actual_qty or 0) - float(r.accounting_qty or 0)) * float(r.conversion_factor or 1)
        if diff > 0:
            key = (r.item, r.item_variant or None, r.batch or None)
            surplus[key] = surplus.get(key, 0.0) + diff
    return surplus


def _check_stock_count_on_post(doc):
    count = _get(doc, "stock_count")
    if not count:
        return
    surplus = _stock_count_surplus(count)
    entered = {}
    for row in _rows(doc):
        key = (_get(row, "item"), _get(row, "item_variant") or None, _get(row, "batch") or None)
        entered[key] = entered.get(key, 0.0) + _num(row, "qty") * (_num(row, "conversion_factor") or 1.0)
    for key, qty in entered.items():
        limit = surplus.get(key, 0.0)
        if qty > limit + EPSILON:
            shown = int(limit) if float(limit).is_integer() else limit
            frappe.throw(f"Кількість „{_item_title(key[0])}“ більша за надлишок за інвентаризацією ({shown})")
    base = frappe.db.get_value("Stock Count", count, "posting_date")
    moment = frappe.utils.get_datetime(f"{_doc_date(doc)} {_get(doc, 'posting_time') or '00:00:00'}")
    start = frappe.utils.get_datetime(f"{str(base)[:10]} {frappe.db.get_value('Stock Count', count, 'posting_time') or '00:00:00'}")
    if moment < start:
        frappe.throw("Дата документа раніше за дату інвентаризації")


def _serial_in_stock(serial_text, item):
    names = frappe.get_all("Serial Number", filters={"serial_number": serial_text, "item": item}, pluck="name")
    for name in names:
        result = frappe.db.sql(
            "select coalesce(sum(qty), 0) "
            "from `tabSerial Numbers Stock` where serial_number = %s",
            (name,),
        )
        if result and float(result[0][0]) > 0:
            return True
    return False


def _check_serials_on_post(doc):
    seen = set()
    for no, row in enumerate(_rows(doc), 1):
        if not _row_uses_serials(row):
            continue
        item = _get(row, "item")
        numbers = [s for s in doc.get(SERIALS) or [] if _get(s, "inventory_row") == (_get(row, "idx") or no)]
        needed = _num(row, "qty") * (_num(row, "conversion_factor") or 1.0)
        if abs(len(numbers) - needed) > EPSILON:
            shown = int(needed) if float(needed).is_integer() else needed
            frappe.throw(f"Кількість серійних номерів ({len(numbers)}) має збігатися з кількістю {shown} у рядку {no}")
        for serial in numbers:
            text = str(_get(serial, "serial_text") or "").strip()
            key = (item, text)
            if key in seen:
                frappe.throw(f"Серійний номер „{text}“ повторюється в документі")
            seen.add(key)
            if _serial_in_stock(text, item):
                frappe.throw(f"Серійний номер „{text}“ уже є на складі")


def check_on_post(doc):
    """Checks on posting: the list and the rows, the stock count, serial numbers, the period; price 0 is a warning."""
    from frappe.beeone.registers import posting

    rows = _rows(doc)
    if not rows:
        frappe.throw("Не заповнено список „Запаси“", frappe.MandatoryError)
    if posting.period_locked(doc):
        frappe.throw(PERIOD_MESSAGE)
    addressed = bool(frappe.db.get_value("Business Unit", _get(doc, "warehouse"), "use_bins"))
    for no, row in enumerate(rows, 1):
        item = _get(row, "item")
        if not item:
            _missing("Номенклатура", no)
        if _num(row, "qty") <= 0:
            _missing("Кількість", no)
        if addressed and not _get(row, "bin"):
            _missing("Комірка", no)
        flags = frappe.db.get_value("Item", item, ["use_variants"], as_dict=True)
        if flags and flags.use_variants and not _get(row, "item_variant"):
            _missing("Характеристика", no)
    _check_stock_count_on_post(doc)
    _check_serials_on_post(doc)
    for no, row in enumerate(rows, 1):
        if not _num(row, "price"):
            frappe.msgprint(f"У рядку {no} не вказано вартість", indicator="orange")
