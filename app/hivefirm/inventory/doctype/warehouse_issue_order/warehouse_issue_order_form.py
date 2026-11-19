# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Warehouse Issue Order: «При створенні», «При копіюванні», «При зміні» of the header, fill by the basis (A25), totals
(SKL-068).

Source of truth: docs/склад/видатковий-ордер.md (A25, «Поведінка полів › Шапка», «Підсумки документа»).
Rows «Запаси» / «Серійні номери»: bin with a balance, quantity, unit, «До відвантаження», picking, scanner (SKL-069).
Choices of header and rows (SKL-070); checks on save and posting are in warehouse_issue_order.py (SKL-070).
"""

import frappe
from frappe.utils import flt

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_change, on_copy, on_create, totals

DOCTYPE = "Warehouse Issue Order"
TO_SHIP = "Stock To Ship"
IN_WAREHOUSES = "Stock In Warehouses"
SERIALS = "Serial Numbers Stock"
TABLE = "inventory"
SERIAL_TABLE = "serial_numbers"
BASIS_WAREHOUSE_FIELD = {"Stock Transfer": "warehouse_from"}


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
    # the issuing warehouse of a Stock Transfer is its sender (А25)
    source = {f: BASIS_WAREHOUSE_FIELD.get(doctype, f) if f == "warehouse" else f for f in fields}
    source = {f: s for f, s in source.items() if meta.has_field(s) or s in ("owner", "name")}
    values = frappe.db.get_value(doctype, name, list(dict.fromkeys(source.values())), as_dict=True) or {}
    return {f: values.get(s) for f, s in source.items()} if values else {}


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


def _signed(movement):
    """Quantity of a register movement: the register stores an expense already with a minus sign."""
    return flt(_get(movement, "qty"))


def _is_own_movement(doc, movement):
    """Movements of this very document are not a part of the balance it is filled by (edit of a posted document)."""
    name = _get(doc, "name")
    return bool(name) and _get(movement, "registrar_type") == DOCTYPE and _get(movement, "registrar") == name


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
        fields=["item", "item_variant", "batch", "qty", "direction", "registrar_type", "registrar"],
        order_by="posting_date asc, posting_time asc, creation asc",
    )
    balance = {}
    for r in rows:
        if _is_own_movement(doc, r):
            continue
        key = (r.get("item"), r.get("item_variant") or None, r.get("batch") or None)
        balance[key] = balance.get(key, 0.0) + _signed(r)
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
    for r in frappe.get_all(
        IN_WAREHOUSES,
        filters=filters,
        fields=["bin", "qty", "direction", "registrar_type", "registrar", "posting_date", "posting_time"],
    ):
        if str(r.get("posting_date"))[:10] == date and str(r.get("posting_time") or "") > time:
            continue
        if _is_own_movement(doc, r):
            continue
        if r.get("bin"):
            balances[r["bin"]] = balances.get(r["bin"], 0.0) + _signed(r)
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


# ---------------------------------------------------------------- rows «Запаси»: on change (SKL-069)


def _renumber(doc):
    for idx, row in enumerate(_rows(doc), start=1):
        _set(row, "idx", idx)


def _line_key(line):
    return _get(line, "item"), _get(line, "item_variant") or None, _get(line, "batch") or None


def expected_qty_for(doc, line):
    """«До відвантаження»: balance of «Stock To Ship» of the basis for the position of the row, in the unit of the row.

    A variant or a batch that is not set in the row does not narrow the position."""
    item, variant, batch = _line_key(line)
    if not item or not _get(doc, "basis_document"):
        return 0.0
    total = 0.0
    for (b_item, b_variant, b_batch), qty in _shipping_balance(doc).items():
        if b_item == item and (not variant or b_variant == variant) and (not batch or b_batch == batch):
            total += qty
    factor = flt(_get(line, "conversion_factor")) or 1.0
    return round(total / factor, 3)


def _refresh_row(doc, line):
    """`expected_qty` and `bin` of the row after a change of its position."""
    _set(line, "expected_qty", expected_qty_for(doc, line))
    _set(line, "bin", pick_bin(doc, line))
    _flag_foreign_serials(doc, line)


def fill_row_by_item(doc, line):
    item = _get(line, "item")
    stock_uom = frappe.db.get_value("Item", item, "stock_uom") if item else None
    if not stock_uom:
        return
    for field in ("item_variant", "batch", "bin"):
        _set(line, field, None)
    _set(line, "uom_doctype", "UOM")
    _set(line, "uom", stock_uom)
    _set(line, "conversion_factor", 1)
    _set(line, "qty", 1)
    _refresh_row(doc, line)


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is not None:
        fill_row_by_item(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is not None:
        _refresh_row(doc, row)


@on_change(DOCTYPE, "inventory.batch")
def on_change_batch(doc, row=None):
    if row is not None:
        _refresh_row(doc, row)


@on_change(DOCTYPE, "inventory.bin")
def on_change_bin(doc, row=None):
    """Serial numbers of the row that are not in the new bin are marked, not removed."""
    if row is not None:
        _flag_foreign_serials(doc, row)


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        _serial_count_hint(doc, row)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is None:
        return
    factor = 1.0
    if _get(row, "uom_doctype") == "Item UOM" and _get(row, "uom"):
        factor = flt(frappe.db.get_value("Item UOM", _get(row, "uom"), "conversion_factor")) or 1.0
    _set(row, "conversion_factor", factor)
    _set(row, "expected_qty", expected_qty_for(doc, row))
    _serial_count_hint(doc, row)


# ---------------------------------------------------------------- serial numbers of a row


def _row_serials(doc, line):
    number = _get(line, "idx")
    return [s for s in _rows(doc, SERIAL_TABLE) if _get(s, "inventory_row") == number]


def _serial_in_place(doc, serial_number, bin_=None, warehouse=None):
    """«На складі» on the warehouse of the document (and in the bin) by the register of serial numbers."""
    conditions = ["serial_number = %s", "state = 'in_stock'", "warehouse = %s"]
    values = [serial_number, warehouse or _get(doc, "warehouse")]
    if bin_:
        conditions.append("bin = %s")
        values.append(bin_)
    result = frappe.db.sql(
        "select coalesce(sum(case when direction = 'receipt' then qty else -qty end), 0) "
        f"from `tabSerial Numbers Stock` where {' and '.join(conditions)}",
        values,
    )
    return bool(result) and flt(result[0][0]) > 0


def foreign_serial_rows(doc, line):
    """Rows of «Серійні номери» of the line whose number is not in the bin of the line."""
    bin_ = _get(line, "bin")
    if not bin_:
        return []
    return [s for s in _row_serials(doc, line) if not _serial_in_place(doc, _get(s, "serial_number"), bin_)]


def _flag_foreign_serials(doc, line):
    foreign = foreign_serial_rows(doc, line)
    if foreign:
        numbers = ", ".join(str(_get(s, "serial_number")) for s in foreign)
        frappe.msgprint(
            f"Серійні номери не з комірки „{_get(line, 'bin')}“ (рядок {_get(line, 'idx')}): {numbers}",
            indicator="orange",
        )
    return foreign


def _serial_count_hint(doc, line):
    count = len(_row_serials(doc, line))
    if not count:
        return
    expected = flt(_get(line, "qty")) * (flt(_get(line, "conversion_factor")) or 1.0)
    if abs(count - expected) > 1e-9:
        frappe.msgprint(
            f"Кількість серійних номерів ({count}) має збігатися з кількістю в рядку {_get(line, 'idx')} ({expected:g})",
            indicator="orange",
        )


def add_serial(doc, row_idx, serial_number):
    """Scanner of serial numbers: adds the number to the row; owner, place and uniqueness are checked."""
    line = next((r for r in _rows(doc) if _get(r, "idx") == row_idx), None)
    if line is None:
        frappe.throw(f"Рядок запасів {row_idx} не знайдено")
    owner = frappe.db.get_value("Serial Number", serial_number, "item")
    if owner != _get(line, "item"):
        frappe.throw(f"Серійний номер „{serial_number}“ не належить номенклатурі рядка {row_idx}")
    if any(_get(s, "serial_number") == serial_number for s in _rows(doc, SERIAL_TABLE)):
        frappe.throw(f"Серійний номер „{serial_number}“ вже є в документі")
    if not _serial_in_place(doc, serial_number, _get(line, "bin") or None):
        frappe.throw(f"Серійний номер „{serial_number}“ відсутній у комірці „{_get(line, 'bin')}“")
    row = {"inventory_row": row_idx, "serial_number": serial_number}
    if hasattr(doc, "append"):
        return doc.append(SERIAL_TABLE, row)
    doc.setdefault(SERIAL_TABLE, []).append(row)
    return row


# ---------------------------------------------------------------- choices


def basis_candidates(doc):
    """Posted basis documents of the organization and the warehouse with a non-zero balance in «Stock To Ship»: {type: [names]}."""
    where = ["warehouse = %s"]
    values = [_get(doc, "warehouse") or ""]
    if _get(doc, "organization"):
        where.append("organization = %s")
        values.append(_get(doc, "organization"))
    if _get(doc, "basis_document_type"):
        where.append("basis_document_type = %s")
        values.append(_get(doc, "basis_document_type"))
    rows = frappe.db.sql(
        "select basis_document_type, basis_document from `tabStock To Ship` "
        f"where {' and '.join(where)} group by basis_document_type, basis_document "
        "having sum(case when direction = 'expense' then -qty else qty end) > 0",
        values,
    )
    result = {}
    for doctype, name in rows:
        if doctype and frappe.db.get_value(doctype, name, "docstatus") == 1:
            result.setdefault(doctype, []).append(name)
    return result


@choice(
    DOCTYPE,
    "warehouse",
    message="Склад „{значення}“ не є ордерним",
)
def warehouse_choice(doc, row=None):
    return {"unit_type": "warehouse", "use_order_scheme": 1, "deletion_mark": 0}


@choice(
    DOCTYPE,
    "basis_document",
    message="За документом „{значення}“ немає очікуваного відвантаження зі складу",
)
def basis_document_choice(doc, row=None):
    candidates = basis_candidates(doc)
    names = sorted({n for names in candidates.values() for n in names})
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "inventory.item", message="Номенклатуру „{значення}“ не оформлено до відвантаження за документом")
def item_choice(doc, row=None):
    items = sorted({key[0] for key in _shipping_balance(doc)}) if _get(doc, "basis_document") else []
    return {"is_group": 0, "disabled": 0, "name": ["in", items or [""]]}


@choice(DOCTYPE, "inventory.item_variant")
def item_variant_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    if not item:
        return {"disabled": 0}
    names = sorted({k[1] for k in _shipping_balance(doc) if k[0] == item and k[1]})
    return {"disabled": 0, "name": ["in", names or [""]]}


@choice(DOCTYPE, "inventory.batch", message="Партія „{значення}“ не належить номенклатурі")
def batch_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    if not item:
        return {"disabled": 0}
    names = sorted({k[2] for k in _shipping_balance(doc) if k[0] == item and k[2]})
    return {"disabled": 0, "item": item, "name": ["in", names or [""]]}


@choice(DOCTYPE, "inventory.bin", message="Комірка „{значення}“ не належить складу")
def bin_choice(doc, row=None):
    filters = {"warehouse": _get(doc, "warehouse") or "", "deletion_mark": 0, "is_group": 0}
    if row is not None and _get(row, "item"):
        filters["name"] = ["in", sorted(_bin_balances(doc, row)) or [""]]
    return filters


@choice(DOCTYPE, "inventory.uom")
def uom_choice(doc, row=None):
    """The base unit of the item or the units owned by it; nothing before the item is chosen."""
    item = _get(row, "item") if row is not None else None
    if not item:
        return {"name": ["in", [""]]}
    return {"item": item}


@choice(DOCTYPE, "serial_numbers.serial_number", message="Серійний номер „{значення}“ відсутній у комірці")
def serial_number_choice(doc, row=None):
    """Owner is the item of the row, state «На складі» on the warehouse and in the bin of the row; no repeats."""
    number = _get(row, "inventory_row") if row is not None else None
    line = next((r for r in _rows(doc) if _get(r, "idx") == number), None)
    if line is None:
        return {"disabled": 0, "name": ["in", [""]]}
    bin_ = _get(line, "bin") or None
    taken = {_get(s, "serial_number") for s in _rows(doc, SERIAL_TABLE) if s is not row}
    names = [
        name
        for name in frappe.get_all("Serial Number", filters={"item": _get(line, "item"), "disabled": 0}, pluck="name")
        if name not in taken and _serial_in_place(doc, name, bin_)
    ]
    return {"item": _get(line, "item"), "disabled": 0, "name": ["in", names or [""]]}


# ---------------------------------------------------------------- picking, scanner


def pickable_positions(doc):
    """Picking: only the positions issued for shipping by the basis (balance of «Stock To Ship» > 0)."""
    return [
        {"item": item, "item_variant": variant, "batch": batch, "qty": qty}
        for (item, variant, batch), qty in _shipping_balance(doc).items()
    ]


def add_item(doc, item, item_variant=None, batch=None, uom=None):
    """Picking and scanner: the row of the same position gets `qty` + 1, otherwise a row is added.

    A position that is not issued for shipping by the basis is refused."""
    allowed = _shipping_balance(doc)
    if not any(
        k[0] == item and (not item_variant or k[1] == item_variant) and (not batch or k[2] == batch) for k in allowed
    ):
        frappe.throw(
            f"Номенклатуру „{item}“ не оформлено до відвантаження за документом „{_get(doc, 'basis_document')}“"
        )
    for line in _rows(doc):
        if _line_key(line) == (item, item_variant or None, batch or None) and (not uom or _get(line, "uom") == uom):
            _set(line, "qty", flt(_get(line, "qty")) + 1)
            _serial_count_hint(doc, line)
            return line
    new = doc.append(TABLE, {"item": item}) if hasattr(doc, "append") else {"item": item}
    if not hasattr(doc, "append"):
        doc.setdefault(TABLE, []).append(new)
    fill_row_by_item(doc, new)
    if item_variant or batch:
        _set(new, "item_variant", item_variant)
        _set(new, "batch", batch)
        _refresh_row(doc, new)
    if uom and uom != _get(new, "uom") and frappe.db.exists("Item UOM", uom):
        _set(new, "uom_doctype", "Item UOM")
        _set(new, "uom", uom)
        on_change_uom(doc, new)
    _renumber(doc)
    return new


def pick(doc, positions):
    """Picking: adds the chosen positions (dicts with item, item_variant, batch) as rows."""
    return [add_item(doc, p["item"], p.get("item_variant"), p.get("batch")) for p in positions]


def scan(doc, barcode, row_idx=None):
    """Scanner: a barcode of a bin sets the bin of the row (the given one, else the last), a barcode of an item adds it."""
    bin_ = frappe.db.get_value("Storage Bin", {"barcode": barcode, "warehouse": _get(doc, "warehouse")}, "name")
    if bin_:
        rows = _rows(doc)
        line = next((r for r in rows if _get(r, "idx") == row_idx), None) if row_idx else (rows[-1] if rows else None)
        if line is None:
            frappe.throw("Спочатку відскануйте номенклатуру")
        _set(line, "bin", bin_)
        _flag_foreign_serials(doc, line)
        return line
    found = frappe.db.get_value(
        "Item Barcode", {"barcode": barcode}, ["item", "item_variant", "batch", "uom"], as_dict=True
    )
    if not found:
        frappe.throw(f"Штрихкод „{barcode}“ не знайдено")
    return add_item(doc, found.item, found.item_variant or None, found.batch or None, found.uom)

