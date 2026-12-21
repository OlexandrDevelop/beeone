# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Stock Count: behaviour of the header — creation, copy, organization, warehouse, date, count period, totals (SKL-021).

Source: docs/склад/інвентаризація-запасів.md (Поведінка полів › Шапка).
The rows and algorithms А19–А21 (SKL-022) are at the end of the file, the checks are SKL-023.
"""

import frappe

from beeone_app.core import forms
from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.inventory import stock_queries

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
    from beeone_app.company.settings import get_setting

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
    from beeone_app.company.settings import is_enabled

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
    """The row after the choice of an item: the document unit, the balance of the item, nothing counted yet, the cost."""
    item = _get(row, "item")
    for field in ("item_variant", "batch", "bin"):
        _set(row, field, None)
    _set(row, "uom_doctype", "UOM")
    if item:
        from beeone_app.products.platform import get_document_uom
        doc_uom = get_document_uom(item)
        _set(row, "uom_doctype", doc_uom["uom_doctype"])
        _set(row, "uom", doc_uom["uom"])
        _set(row, "conversion_factor", doc_uom["conversion_factor"])
    else:
        _set(row, "uom", None)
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


# ---------------------------------------------------------------- choices and checks (SKL-023)
# Source: docs/склад/інвентаризація-запасів.md (Поведінка полів › Обмеження вибору, Перевірки).

STOCK_ITEM_TYPES = ("stock",)
WAREHOUSE_TYPES = ("warehouse", "retail_store")
STALE_WARNING = "Облікові залишки застаріли, оновіть за обліком"
LATE_DATE_MESSAGE = "Дата інвентаризації пізніша за завтрашню"
PERIOD_MESSAGE = "Дата документа в закритому періоді"
HEADER_LABELS = {"organization": "Організація", "warehouse": "Склад", "department": "Підрозділ"}
EPSILON = 1e-9


@choice(DOCTYPE, "warehouse", message="Структурна одиниця „{значення}“ не є складом")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", list(WAREHOUSE_TYPES)], "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "department", message="Структурна одиниця „{значення}“ не є підрозділом")
def department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "responsible")
def responsible_choice(doc, row=None):
    return {"state": ["!=", "dismissed"], "deletion_mark": 0}


@choice(DOCTYPE, "inventory.item")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(STOCK_ITEM_TYPES)]}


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


def check_header(doc):
    """Checks on save of the header: required fields, the types of the units, the count period."""
    for field, label in HEADER_LABELS.items():
        if not _get(doc, field):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)
    warehouse = _get(doc, "warehouse")
    unit_type = frappe.db.get_value("Business Unit", warehouse, "unit_type")
    if unit_type not in WAREHOUSE_TYPES:
        frappe.throw(f"Структурна одиниця „{_title('Business Unit', warehouse)}“ не є складом")
    department = _get(doc, "department")
    if frappe.db.get_value("Business Unit", department, "unit_type") != "department":
        frappe.throw(f"Структурна одиниця „{_title('Business Unit', department)}“ не є підрозділом")
    start, end = _get(doc, "count_start"), _get(doc, "count_end")
    if start and end and frappe.utils.getdate(end) < frappe.utils.getdate(start):
        frappe.throw("Закінчення інвентаризації раніше за початок")


def _check_row_owner(doc, row, no):
    item = _get(row, "item")
    if not item:
        return
    if frappe.db.get_value("Item", item, "item_type") not in STOCK_ITEM_TYPES:
        frappe.throw(f"Номенклатура „{_item_title(item)}“ (рядок {no}) не є запасом")
    name = _item_title(item)
    variant, batch = _get(row, "item_variant"), _get(row, "batch")
    if variant and frappe.db.get_value("Item Variant", variant, "item") != item:
        frappe.throw(f"Характеристика „{_title('Item Variant', variant, 'variant_name')}“ не належить номенклатурі „{name}“")
    if batch and frappe.db.get_value("Item Batch", batch, "item") != item:
        frappe.throw(f"Партія „{_title('Item Batch', batch, 'batch_no')}“ не належить номенклатурі „{name}“ (рядок {no})")
    bin_ = _get(row, "bin")
    if bin_ and frappe.db.get_value("Storage Bin", bin_, "warehouse") != _get(doc, "warehouse"):
        warehouse = _get(doc, "warehouse")
        frappe.throw(
            f"Комірка „{_title('Storage Bin', bin_, 'code') or bin_}“ не належить складу „{_title('Business Unit', warehouse)}“ (рядок {no})"
        )
    uom = _get(row, "uom")
    if uom and _get(row, "uom_doctype") == "Item UOM":
        if frappe.db.get_value("Item UOM", uom, "item") != item:
            frappe.throw(f"Одиниця „{_title('Item UOM', uom, 'uom_name')}“ не належить номенклатурі „{name}“ (рядок {no})")
    elif uom and uom != _base_uom(item):
        frappe.throw(f"Одиниця „{uom}“ не належить номенклатурі „{name}“ (рядок {no})")


def check_rows(doc):
    """Checks on save of the rows: ownership of the references, no duplicates, quantities ≥ 0; the factor is rewritten."""
    seen = {}
    for no, row in enumerate(_rows(doc), 1):
        _check_row_owner(doc, row, no)
        if _get(row, "item"):
            key = tuple(_get(row, f) or None for f in ("item", "item_variant", "batch", "bin"))
            if key in seen:
                frappe.throw(f"Рядок {no} дублює рядок {seen[key]}")
            seen[key] = no
        if _num(row, "actual_qty") < 0:
            frappe.throw(f"Фактична кількість у рядку {no} не може бути від'ємною")
        if _num(row, "accounting_qty") < 0:
            frappe.throw(f"Облікова кількість у рядку {no} не може бути від'ємною")
        if _get(row, "item"):
            _set(row, "conversion_factor", _factor(row))


def _missing(column, no):
    frappe.throw(f"Не заповнено колонку „{column}“ у рядку {no} списку „Запаси“")


def check_on_post(doc):
    """Checks on posting: the rows, the period and the date; a stale accounting balance is only a warning."""
    from frappe.beeone.registers import posting

    rows = _rows(doc)
    if not rows:
        frappe.throw("Не заповнено список „Запаси“")
    if posting.period_locked(doc):
        frappe.throw(PERIOD_MESSAGE)
    day = frappe.utils.getdate(_get(doc, "posting_date") or frappe.utils.today())
    if day > frappe.utils.add_days(frappe.utils.getdate(frappe.utils.today()), 1):
        frappe.throw(LATE_DATE_MESSAGE)
    addressed = bool(frappe.db.get_value("Business Unit", _get(doc, "warehouse"), "use_bins"))
    stale = False
    for no, row in enumerate(rows, 1):
        item = _get(row, "item")
        if not item:
            _missing("Номенклатура", no)
        if addressed and not _get(row, "bin"):
            _missing("Комірка", no)
        flags = frappe.db.get_value("Item", item, ["use_variants", "use_batches"], as_dict=True)
        if flags.use_variants and not _get(row, "item_variant"):
            _missing("Характеристика", no)
        if flags.use_batches and not _get(row, "batch"):
            _missing("Партія", no)
        factor = _num(row, "conversion_factor", 1.0)
        if abs(_row_balance(doc, row) - _num(row, "accounting_qty") * factor) > EPSILON:
            stale = True
    if stale:
        frappe.msgprint(STALE_WARNING, indicator="orange")


# ---------------------------------------------------------------- posting without movements, status (SKL-024)
# Source: docs/склад/інвентаризація-запасів.md (Рухи по регістрах, Статуси).

CONSEQUENCES_EXIST = "За інвентаризацією є оприбуткування/списання — скасувати проведення неможливо"
CONSEQUENCE_DOCTYPES = ("Stock Surplus", "Stock Write-off")


def _consequences(doc):
    """Posted consequence documents of the count: {doctype: [names]}."""
    found = {}
    for doctype in CONSEQUENCE_DOCTYPES:
        names = frappe.get_all(doctype, filters={"stock_count": _get(doc, "name"), "docstatus": 1}, pluck="name")
        if names:
            found[doctype] = names
    return found


def check_no_consequences(doc):
    """Cancelling or editing in place is refused while a posted Stock Surplus / Stock Write-off refers to the count."""
    if not _get(doc, "name"):
        return
    if _consequences(doc):
        frappe.throw(CONSEQUENCES_EXIST)


def _position(row):
    return (_get(row, "item"), _get(row, "item_variant") or None, _get(row, "batch") or None)


def _covered(doc, doctype, child):
    """Σ qty × conversion_factor of the posted documents by position."""
    names = _consequences(doc).get(doctype) or []
    total = {}
    if not names:
        return total
    for r in frappe.get_all(
        child, filters={"parent": ["in", names], "parenttype": doctype},
        fields=["item", "item_variant", "batch", "qty", "conversion_factor"],
    ):
        key = _position(r)
        total[key] = total.get(key, 0.0) + float(r.qty or 0) * float(r.conversion_factor or 1)
    return total


def count_status(doc):
    """Calculated list mark: not_posted / posted_not_processed / processed (the document has no states)."""
    if int(_get(doc, "docstatus", 0) or 0) != 1:
        return "not_posted"
    deviation = {}
    for row in _rows(doc):
        qty = float(_get(row, "deviation_qty", 0) or 0) * _num(row, "conversion_factor", 1.0)
        key = _position(row)
        deviation[key] = deviation.get(key, 0.0) + qty
    surplus = _covered(doc, "Stock Surplus", "Stock Surplus Item")
    written_off = _covered(doc, "Stock Write-off", "Stock Write-off Item")
    for key, dev in deviation.items():
        if dev > EPSILON and surplus.get(key, 0.0) < dev - EPSILON:
            return "posted_not_processed"
        if dev < -EPSILON and written_off.get(key, 0.0) < -dev - EPSILON:
            return "posted_not_processed"
    return "processed"


STATUS_LABELS = {
    "not_posted": "Не проведено",
    "posted_not_processed": "Проведено, не оформлено",
    "processed": "Оформлено",
}


# ---------------------------------------------------------------- create on the basis (SKL-025)
# Source: docs/склад/інвентаризація-запасів.md (Введення на підставі; Алгоритми).

NO_BIN_PAIRS = "Немає розбіжностей між комірками для переміщення"
NOT_POSTED = "Інвентаризацію „{0}“ не проведено"


def check_posted_basis(doc):
    if int(_get(doc, "docstatus", 0) or 0) != 1:
        frappe.throw(NOT_POSTED.format(_get(doc, "name")))


def transfer_pairs(doc):
    """Pairs [(surplus row, shortage row, qty in base units)] of the rows of one position (item, variant, batch).

    A surplus is covered by the shortages of other bins in the order of the rows; the remainder is not moved.
    """
    groups = {}
    for row in _rows(doc):
        deviation = float(_get(row, "deviation_qty", 0) or 0)
        if abs(deviation) <= EPSILON or not _get(row, "bin") or not _get(row, "item"):
            continue
        group = groups.setdefault(_position(row), {"surplus": [], "shortage": []})
        left = abs(deviation) * _num(row, "conversion_factor", 1.0)
        group["surplus" if deviation > 0 else "shortage"].append([row, left])
    pairs = []
    for group in groups.values():
        for surplus in group["surplus"]:
            for shortage in group["shortage"]:
                if surplus[1] <= EPSILON:
                    break
                if shortage[1] <= EPSILON or _get(surplus[0], "bin") == _get(shortage[0], "bin"):
                    continue
                qty = min(surplus[1], shortage[1])
                surplus[1] -= qty
                shortage[1] -= qty
                pairs.append((surplus[0], shortage[0], qty))
    return pairs


def basis_flags(doc):
    """Availability of the commands «Створити на підставі» of a posted count: surplus, shortage, bin pair."""
    if int(_get(doc, "docstatus", 0) or 0) != 1:
        return {"surplus": False, "shortage": False, "transfer": False}
    deviations = [float(_get(row, "deviation_qty", 0) or 0) for row in _rows(doc)]
    return {
        "surplus": any(d > EPSILON for d in deviations),
        "shortage": any(d < -EPSILON for d in deviations),
        "transfer": bool(transfer_pairs(doc)),
    }
