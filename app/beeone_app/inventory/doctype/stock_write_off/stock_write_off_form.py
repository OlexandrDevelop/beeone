# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Stock Write-off: behaviour of the header — creation, copy, kind, expense item, culprit, warehouse, stock count (SKL-037).

Source: docs/склад/списання-запасів.md (Поведінка полів › Шапка), алгоритм А16 (fill by the stock count, rows are SKL-041).
The visibility and the required flag of culprit / compensation_amount are in the DocType (depends_on, mandatory_depends_on).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Stock Write-off"
TABLE = "inventory"

# the default expense item of a kind; «to_expenses» has none
DEFAULT_EXPENSE_ITEM_TITLES = {
    "shortage": "Нестачі запасів",
    "spoilage": "Псування запасів",
}

CONFIRM_FILL_BY_COUNT = "Заповнити за інвентаризацією?"
CONFIRM_ORGANIZATION = "Склад, на який немає прав, буде очищено. Продовжити?"


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _setting(name):
    from beeone_app.company.settings import get_setting

    if not frappe.get_meta("BeeOne Settings").has_field(name):
        return None
    return get_setting(name)


def _user_organization():
    return _user_default("organization") or _setting("default_organization")


def _main_warehouse():
    return _user_default("warehouse") or _setting("default_warehouse")


def _main_department():
    return _user_default("department") or _setting("default_department")


def _main_business_line():
    return _setting("default_business_line")


def _default_expense_item(kind):
    """The default expense item of the kind (by predefined_id or title), None for «to_expenses» or when it is not in the base."""
    if not kind or kind == "to_expenses":
        return None
    found = frappe.get_all(
        "Income Expense Item",
        filters={"predefined_id": kind, "item_kind": "expense", "is_group": 0, "deletion_mark": 0},
        pluck="name",
        limit_page_length=1,
    )
    if found:
        return found[0]
    titles = [DEFAULT_EXPENSE_ITEM_TITLES.get(kind), "Нестачі і втрати", "Нестачі"]
    for title in titles:
        if not title:
            continue
        found = frappe.get_all(
            "Income Expense Item",
            filters={"title": title, "item_kind": "expense", "is_group": 0, "deletion_mark": 0},
            pluck="name",
            limit_page_length=1,
        )
        if found:
            return found[0]
    return None


def _is_default_of_other_kind(item, kind):
    return any(
        _default_expense_item(other) == item for other in DEFAULT_EXPENSE_ITEM_TITLES if other != kind
    )


def _clear_foreign_bins(doc):
    """The bin of a row is cleared when it does not belong to the warehouse."""
    for row in _rows(doc):
        if row.get("bin") and frappe.db.get_value("Storage Bin", row.bin, "warehouse") != doc.get("warehouse"):
            row.bin = None


NO_SHORTAGE = "Немає нестач для списання"
CONFIRM_REFILL = "Табличну частину буде перезаповнено за інвентаризацією. Продовжити?"
SHORTAGE_REASON = "Нестача за інвентаризацією {number}"


def check_count_basis(count):
    """А16 precondition: the stock count is posted and has a shortage row."""
    docstatus = frappe.db.get_value("Stock Count", count, "docstatus")
    if docstatus != 1:
        frappe.throw(f"Інвентаризацію „{count}“ не проведено")
    has_shortage = frappe.db.sql(
        "select 1 from `tabStock Count Item` where parent = %s and parenttype = 'Stock Count'"
        " and coalesce(actual_qty, 0) < coalesce(accounting_qty, 0) limit 1",
        count,
    )
    if not has_shortage:
        frappe.throw(NO_SHORTAGE)


def _fill_by_stock_count(doc, count=None):
    """А16: the rows with a shortage (actual_qty < accounting_qty), qty = the difference in the unit of the row."""
    count = count or doc.get("stock_count")
    if not count:
        return
    source_rows = frappe.get_all(
        "Stock Count Item",
        filters={"parent": count, "parenttype": "Stock Count"},
        fields=["item", "item_variant", "batch", "bin", "uom_doctype", "uom", "conversion_factor", "accounting_qty", "actual_qty"],
        order_by="idx asc",
    )
    for src in source_rows:
        diff = float(src.accounting_qty or 0) - float(src.actual_qty or 0)
        if diff <= 0:
            continue
        doc.append(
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
                "reason": SHORTAGE_REASON.format(number=count),
            },
        )


def fill_from_count(doc):
    """Command «Заповнити за інвентаризацією»: А16 for a document with `stock_count`; a non-empty table asks to confirm."""
    count = doc.get("stock_count")
    if not count:
        frappe.throw("Не вказано інвентаризацію")
    check_count_basis(count)
    if _rows(doc):
        confirm(CONFIRM_REFILL, key="refill_by_stock_count")
        doc.set(TABLE, [])
    _fill_by_stock_count(doc, count)


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_stock_write_off(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.warehouse = _main_warehouse()
    doc.department = _main_department()
    doc.business_line = _main_business_line()
    doc.culprit = None
    doc.compensation_amount = None
    doc.total_cost = None
    # on the basis of a stock count: the shortage, the organization and the warehouse come from it
    count = doc.get("stock_count")
    if count:
        doc.operation_kind = "shortage"
        values = frappe.db.get_value("Stock Count", count, ["organization", "warehouse", "department"], as_dict=True)
        if values:
            doc.organization = values.organization or doc.organization
            doc.warehouse = values.warehouse or doc.warehouse
            doc.department = values.department or doc.department
        if not _rows(doc):
            _fill_by_stock_count(doc, count)
    else:
        doc.operation_kind = "to_expenses"
    doc.expense_item = _default_expense_item(doc.operation_kind)


@on_copy(DOCTYPE)
def on_copy_stock_write_off(doc, source):
    # the number is assigned at the first save; the kind and the culprit come from the original
    doc.name = None
    doc.operation_kind = source.get("operation_kind")
    doc.culprit = source.get("culprit")
    doc.total_cost = None
    if doc.get("culprit") and doc.get("operation_kind") != "shortage":
        doc.culprit = None
        doc.compensation_amount = None


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    kind = doc.get("operation_kind")
    item = doc.get("expense_item")
    # a manually chosen item stays; an empty one or the default of another kind is replaced
    if not item or _is_default_of_other_kind(item, kind):
        doc.expense_item = _default_expense_item(kind)
    if kind != "shortage":
        doc.culprit = None
        doc.compensation_amount = None


@on_change(DOCTYPE, "culprit")
def on_change_culprit(doc, row=None):
    # the amount is required by the DocType once the culprit is set; it is never prefilled (the commission defines it)
    if not doc.get("culprit"):
        doc.compensation_amount = None


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    # the stock in the picking is read for the new warehouse by the rows form (SKL-038)
    _clear_foreign_bins(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The warehouse the user has no rights to is cleared (RLS of the Business Unit)."""
    warehouse = doc.get("warehouse")
    if not warehouse or frappe.has_permission("Business Unit", "read", warehouse):
        return
    confirm(CONFIRM_ORGANIZATION, key="clear_organization_warehouse")
    doc.warehouse = None
    _clear_foreign_bins(doc)


@on_change(DOCTYPE, "stock_count")
def on_change_stock_count(doc, row=None):
    count = doc.get("stock_count")
    if not count:
        return
    values = frappe.db.get_value("Stock Count", count, ["organization", "warehouse"], as_dict=True)
    if values:
        doc.organization = values.organization or doc.get("organization")
        doc.warehouse = values.warehouse or doc.get("warehouse")
        _clear_foreign_bins(doc)
    if not _rows(doc):
        confirm(CONFIRM_FILL_BY_COUNT, key="fill_by_stock_count")
        _fill_by_stock_count(doc)


# ---------------------------------------------------------------- rows «Запаси» and «Серійні номери» (SKL-038)
# Source: docs/склад/списання-запасів.md (Поведінка полів › ТЧ «Запаси», ТЧ «Серійні номери»).

SERIALS = "serial_numbers"
STOCK_ITEM_TYPES = ("stock",)


def _get(row, field, default=None):
    value = row.get(field) if hasattr(row, "get") else getattr(row, field, default)
    return default if value is None else value


def _set(row, field, value):
    if hasattr(row, "set"):
        row.set(field, value)
    else:
        setattr(row, field, value)


def _num(row, field, default=0.0):
    return float(_get(row, field, default) or default)


def _balance_sql(extra=""):
    return (
        "select {cols} from `tabStock In Warehouses` where warehouse = %s {extra} "
        "group by {group} having sum(qty) > 0"
    ).replace("{extra}", extra)


def _bins_with_balance(warehouse, item):
    """Bins of the warehouse where the item has a non-zero balance."""
    if not warehouse or not item:
        return []
    rows = frappe.db.sql(
        _balance_sql("and item = %s and bin is not null and bin != ''").format(cols="bin", group="bin"),
        (warehouse, item),
    )
    return [r[0] for r in rows]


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


def _default_bin(doc, item):
    """The only bin with a balance of the item, otherwise the main bin of the warehouse."""
    bins = _bins_with_balance(doc.get("warehouse"), item)
    return bins[0] if len(bins) == 1 else _main_bin(doc.get("warehouse"))


def fill_row_by_item(doc, row):
    item = _get(row, "item")
    stock_uom = frappe.db.get_value("Item", item, "stock_uom") if item else None
    if not stock_uom:
        return
    for field in ("item_variant", "batch", "bin"):
        _set(row, field, None)
    from beeone_app.products.platform import get_document_uom
    doc_uom = get_document_uom(item)
    _set(row, "uom_doctype", doc_uom["uom_doctype"])
    _set(row, "uom", doc_uom["uom"])
    _set(row, "conversion_factor", doc_uom["conversion_factor"])
    _set(row, "qty", 1)
    _set(row, "bin", _default_bin(doc, item))
    # `reason` is left as it is


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is not None:
        fill_row_by_item(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    """The batch that does not belong to the item is cleared."""
    if row is None:
        return
    batch = _get(row, "batch")
    if batch and frappe.db.get_value("Item Batch", batch, "item") != _get(row, "item"):
        _set(row, "batch", None)


@on_change(DOCTYPE, "inventory.batch")
def on_change_batch(doc, row=None):
    if row is not None:
        _drop_foreign_serials(doc, row)


@on_change(DOCTYPE, "inventory.bin")
def on_change_bin(doc, row=None):
    if row is not None:
        _drop_foreign_serials(doc, row)


def _drop_foreign_serials(doc, row):
    """The serial numbers of the row must lie in its bin; the ones that do not are dropped with a notice."""
    bin_ = _get(row, "bin")
    if not bin_:
        return
    number = _get(row, "idx")
    kept, dropped = [], []
    for serial in list(doc.get(SERIALS) or []):
        if _get(serial, "inventory_row") == number and not _serial_in_place(doc, _get(serial, "serial_number"), bin_):
            dropped.append(serial)
        else:
            kept.append(serial)
    if dropped:
        doc.set(SERIALS, kept)
        frappe.msgprint("Серійні номери, яких немає в комірці, видалено з рядка", indicator="orange")


def _serial_count_hint(doc, row):
    number = _get(row, "idx")
    count = sum(1 for s in doc.get(SERIALS) or [] if _get(s, "inventory_row") == number)
    if not count:
        return
    expected = _num(row, "qty") * _num(row, "conversion_factor", 1.0)
    if abs(count - expected) > 1e-9:
        frappe.msgprint(
            f"Кількість серійних номерів ({count}) має збігатися з кількістю в рядку {number} ({expected:g})",
            indicator="orange",
        )


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        _serial_count_hint(doc, row)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    """The factor comes from the catalog of the item units; the main unit has 1."""
    if row is None:
        return
    factor = 1.0
    if _get(row, "uom_doctype") == "Item UOM" and _get(row, "uom"):
        factor = float(frappe.db.get_value("Item UOM", row.uom, "conversion_factor") or 1)
    _set(row, "conversion_factor", factor)
    _serial_count_hint(doc, row)


# ---------------------------------------------------------------- picking and choices


def picking_items(doc):
    """Picking: only the items with a non-zero balance on the warehouse."""
    warehouse = doc.get("warehouse")
    if not warehouse:
        return []
    rows = frappe.db.sql(_balance_sql().format(cols="item", group="item, bin"), (warehouse,))
    return sorted({r[0] for r in rows})


def pick(doc, item, **kwargs):
    """Adds a row of the item with the balance of the warehouse (the main unit, 1 piece, the bin with the balance)."""
    if item not in picking_items(doc):
        return None
    row = doc.append(TABLE, {"item": item})
    fill_row_by_item(doc, row)
    return row


@choice(DOCTYPE, "inventory.item", message="Номенклатура „{значення}“ не є запасом")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(STOCK_ITEM_TYPES)]}


@choice(DOCTYPE, "inventory.bin", message="Комірка „{значення}“ не належить складу або не має залишку")
def bin_choice(doc, row=None):
    filters = {"warehouse": doc.get("warehouse") or "", "deletion_mark": 0, "is_group": 0}
    item = _get(row, "item") if row is not None else None
    if item:
        filters["name"] = ["in", _bins_with_balance(doc.get("warehouse"), item) or [""]]
    return filters


def _serial_in_place(doc, serial_number, bin_=None):
    """True when the number is in stock on the warehouse (and in the bin)."""
    conditions = ["serial_number = %s", "warehouse = %s"]
    values = [serial_number, doc.get("warehouse")]
    if bin_:
        conditions.append("bin = %s")
        values.append(bin_)
    result = frappe.db.sql(
        "select coalesce(sum(qty), 0) "
        f"from `tabSerial Numbers Stock` where {' and '.join(conditions)}",
        values,
    )
    return bool(result) and float(result[0][0]) > 0


@choice(DOCTYPE, "serial_numbers.serial_number", message="Серійний номер „{значення}“ відсутній на складі")
def serial_number_choice(doc, row=None):
    number = _get(row, "inventory_row") if row is not None else None
    inventory = next((r for r in _rows(doc) if _get(r, "idx") == number), None)
    if inventory is None:
        return {"disabled": 0, "name": ["in", [""]]}
    bin_ = _get(inventory, "bin") or None
    filters = {"item": _get(inventory, "item"), "disabled": 0}
    taken = {_get(s, "serial_number") for s in doc.get(SERIALS) or [] if s is not row}
    names = [
        name
        for name in frappe.get_all("Serial Number", filters=filters, pluck="name")
        if name not in taken and _serial_in_place(doc, name, bin_)
    ]
    filters["name"] = ["in", names or [""]]
    return filters


# ---------------------------------------------------------------- choices and checks (SKL-039)
# Source: docs/склад/списання-запасів.md (Поведінка полів › Обмеження вибору, Перевірки; Перевірки при записі і проведенні).

WAREHOUSE_TYPES = ("warehouse", "retail_store")
PERIOD_MESSAGE = "Дата документа в закритому періоді"
HEADER_LABELS = {
    "organization": "Організація",
    "warehouse": "Склад",
    "department": "Підрозділ",
    "expense_item": "Стаття витрат",
    "business_line": "Напрям діяльності",
}
EPSILON = 1e-9


def _count_names_with_shortage(organization):
    """Posted stock counts of the organization that have at least one row with actual_qty < accounting_qty."""
    if not organization:
        return [""]
    names = frappe.db.sql(
        "select distinct c.name from `tabStock Count` c join `tabStock Count Item` i on i.parent = c.name "
        "where c.docstatus = 1 and c.organization = %s and i.actual_qty < i.accounting_qty",
        (organization,),
    )
    return [n[0] for n in names] or [""]


def _batches_with_balance(warehouse, item):
    """Batches of the item that have a positive balance of the register «Stock» on the warehouse."""
    if not warehouse or not item:
        return []
    rows = frappe.db.sql(
        "select batch from `tabStock` where warehouse = %s and item = %s and batch is not null and batch != '' "
        "group by batch having sum(qty) > 0",
        (warehouse, item),
    )
    return [r[0] for r in rows]


@choice(DOCTYPE, "warehouse", message="Структурна одиниця „{значення}“ не є складом")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", list(WAREHOUSE_TYPES)], "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "department", message="Структурна одиниця „{значення}“ не є підрозділом")
def department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "expense_item", message="Стаття „{значення}“ не є статтею витрат")
def expense_item_choice(doc, row=None):
    return {"item_kind": "expense", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "business_line")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "stock_count", message="Інвентаризація „{значення}“ належить іншому складу/організації")
def stock_count_choice(doc, row=None):
    organization = _get(doc, "organization")
    return {"docstatus": 1, "organization": organization or "", "name": ["in", _count_names_with_shortage(organization)]}


@choice(DOCTYPE, "culprit")
def culprit_choice(doc, row=None):
    # the culprit exists only for the kind «Нестача»; for other kinds nothing can be chosen
    if _get(doc, "operation_kind") != "shortage":
        return {"name": ["in", [""]]}
    return {"deletion_mark": 0}


@choice(DOCTYPE, "responsible")
def responsible_choice(doc, row=None):
    return {"state": ["!=", "dismissed"], "deletion_mark": 0}


@choice(DOCTYPE, "inventory.item_variant")
def item_variant_choice(doc, row=None):
    return {"item": _get(row, "item") or "", "disabled": 0}


@choice(DOCTYPE, "inventory.batch", message="Партія „{значення}“ не належить номенклатурі або не має залишку на складі")
def batch_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    names = _batches_with_balance(_get(doc, "warehouse"), item)
    return {"item": item or "", "disabled": 0, "name": ["in", names or [""]]}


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


def _is_serial_item(item):
    return bool(frappe.db.get_value("Item", item, "use_serial_numbers"))


def check_header(doc):
    """Checks on save of the header: required fields, types of the units, the expense item, the stock count."""
    for field, label in HEADER_LABELS.items():
        if not _get(doc, field):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)
    warehouse = _get(doc, "warehouse")
    if frappe.db.get_value("Business Unit", warehouse, "unit_type") not in WAREHOUSE_TYPES:
        frappe.throw(f"Структурна одиниця „{_title('Business Unit', warehouse)}“ не є складом")
    department = _get(doc, "department")
    if frappe.db.get_value("Business Unit", department, "unit_type") != "department":
        frappe.throw(f"Структурна одиниця „{_title('Business Unit', department)}“ не є підрозділом")
    expense_item = _get(doc, "expense_item")
    if frappe.db.get_value("Income Expense Item", expense_item, "item_kind") != "expense":
        frappe.throw(f"Стаття „{_title('Income Expense Item', expense_item)}“ не є статтею витрат")
    count = _get(doc, "stock_count")
    if count:
        values = frappe.db.get_value("Stock Count", count, ["organization", "warehouse"], as_dict=True)
        if not values or values.organization != _get(doc, "organization") or values.warehouse != warehouse:
            frappe.throw(f"Інвентаризація „{count}“ належить іншому складу/організації")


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
    if bin_ and frappe.db.get_value("Storage Bin", bin_, "warehouse") != warehouse:
        frappe.throw(f"Комірка „{_title('Storage Bin', bin_, 'code')}“ не належить складу „{_title('Business Unit', warehouse)}“ (рядок {no})")
    uom = _get(row, "uom")
    if uom and _get(row, "uom_doctype") == "Item UOM":
        if frappe.db.get_value("Item UOM", uom, "item") != item:
            frappe.throw(f"Одиниця „{_title('Item UOM', uom, 'uom_name')}“ не належить номенклатурі „{name}“ (рядок {no})")
    elif uom and uom != frappe.db.get_value("Item", item, "stock_uom"):
        frappe.throw(f"Одиниця „{uom}“ не належить номенклатурі „{name}“ (рядок {no})")


def check_rows(doc):
    """Checks on save of the rows: the references belong to their owners."""
    for no, row in enumerate(_rows(doc), 1):
        _check_row_owner(doc, row, no)


def _stock_count_shortage(count):
    """{(item, item_variant, batch): shortage in base units} over the rows of the stock count with a shortage."""
    shortage = {}
    rows = frappe.get_all(
        "Stock Count Item",
        filters={"parent": count, "parenttype": "Stock Count"},
        fields=["item", "item_variant", "batch", "conversion_factor", "accounting_qty", "actual_qty"],
    )
    for r in rows:
        diff = (float(r.accounting_qty or 0) - float(r.actual_qty or 0)) * float(r.conversion_factor or 1)
        if diff > 0:
            key = (r.item, r.item_variant or None, r.batch or None)
            shortage[key] = shortage.get(key, 0.0) + diff
    return shortage


def _check_stock_count_on_post(doc):
    count = _get(doc, "stock_count")
    if not count:
        return
    shortage = _stock_count_shortage(count)
    # the shortage is per item: the sum of the quantities of an item over all its rows
    by_item, limits = {}, {}
    for (item, _variant, _batch), qty in shortage.items():
        limits[item] = limits.get(item, 0.0) + qty
    for row in _rows(doc):
        item = _get(row, "item")
        by_item[item] = by_item.get(item, 0.0) + _num(row, "qty") * (_num(row, "conversion_factor") or 1.0)
    for item, qty in by_item.items():
        limit = limits.get(item, 0.0)
        if qty > limit + EPSILON:
            shown = int(limit) if float(limit).is_integer() else limit
            frappe.throw(f"Кількість „{_item_title(item)}“ більша за нестачу за інвентаризацією ({shown})")
    base = frappe.db.get_value("Stock Count", count, ["posting_date", "posting_time"], as_dict=True)
    day = str(_get(doc, "posting_date") or frappe.utils.nowdate())[:10]
    moment = frappe.utils.get_datetime(f"{day} {_get(doc, 'posting_time') or '00:00:00'}")
    start = frappe.utils.get_datetime(f"{str(base.posting_date)[:10]} {base.posting_time or '00:00:00'}")
    if moment < start:
        frappe.throw("Дата документа раніше за дату інвентаризації")


def _check_culprit_on_post(doc):
    culprit = _get(doc, "culprit")
    if not culprit:
        return
    if _get(doc, "operation_kind") != "shortage":
        frappe.throw("Винну особу можна вказати лише для нестачі")
    if not frappe.db.get_value("Individual", culprit, "counterparty"):
        frappe.throw(f"У фізичної особи „{_title('Individual', culprit, 'full_name')}“ не вказано контрагента")
    if _num(doc, "compensation_amount") <= 0:
        frappe.throw("Вкажіть суму відшкодування")


def _check_serials_on_post(doc):
    seen = set()
    warehouse = _get(doc, "warehouse")
    for no, row in enumerate(_rows(doc), 1):
        item = _get(row, "item")
        if not _is_serial_item(item):
            continue
        number = _get(row, "idx") or no
        numbers = [s for s in doc.get(SERIALS) or [] if _get(s, "inventory_row") == number]
        needed = _num(row, "qty") * (_num(row, "conversion_factor") or 1.0)
        if abs(len(numbers) - needed) > EPSILON:
            shown = int(needed) if float(needed).is_integer() else needed
            frappe.throw(f"Кількість серійних номерів ({len(numbers)}) має збігатися з кількістю {shown} у рядку {no}")
        for serial in numbers:
            name = _get(serial, "serial_number")
            text = frappe.db.get_value("Serial Number", name, "serial_number") or name
            if name in seen:
                frappe.throw(f"Серійний номер „{text}“ повторюється в документі")
            seen.add(name)
            if not _serial_in_place(doc, name, _get(row, "bin") or None):
                frappe.throw(f"Серійний номер „{text}“ відсутній на складі „{_title('Business Unit', warehouse)}“")


def check_on_post(doc):
    """Checks on posting: the list and the rows, the stock count, the culprit, serial numbers, the period.

    The balances of the stock and of the bins are checked by the registers (SKL-012/013) over the movements (SKL-040).
    """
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
    _check_culprit_on_post(doc)
    _check_serials_on_post(doc)
