# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Warehouse Receipt Order: behaviour of the header — creation, copy, organization, warehouse, basis, totals (SKL-060)
and the algorithm А24 «Заповнення за підставою».

Source: docs/склад/прибутковий-ордер.md (Алгоритми А24; Поведінка полів › Шапка; Підсумки документа).
The rows «Запаси» and «Серійні номери» are SKL-061 (below), the choice restrictions and checks are SKL-062 (below).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create, totals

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
    from beeone_app.company.settings import get_setting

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
    from beeone_app.inventory.stock_queries import _conditions, _sum_by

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


# ---------------------------------------------------------------- rows «Запаси» and «Серійні номери» (SKL-061)
# Source: docs/склад/прибутковий-ордер.md (Поведінка полів › ТЧ «Запаси», ТЧ «Серійні номери»).


def _set(row, field, value):
    if hasattr(row, "set"):
        row.set(field, value)
    else:
        setattr(row, field, value)


def _num(row, field, default=0.0):
    return float(_get(row, field, default) or default)


def _row_factor(row):
    """The factor of the unit of the row: 1 for the main unit, the one of the item unit otherwise."""
    if _get(row, "uom_doctype") == "Item UOM" and _get(row, "uom"):
        return float(frappe.db.get_value("Item UOM", row.uom, "conversion_factor") or 1)
    return 1.0


def expected_qty(doc, row):
    """The remainder of the expected receipt of the basis for the position of the row, in the unit of the row.

    The variant and the batch narrow the remainder only when they are set in the row."""
    item = _get(row, "item")
    basis = _get(doc, "basis_document")
    if not (item and basis):
        return 0.0
    variant, batch = _get(row, "item_variant") or None, _get(row, "batch") or None
    base = sum(
        qty
        for (r_item, r_variant, r_batch), qty in _remainders(basis, _get(doc, "warehouse") or _basis_warehouse(doc)).items()
        if r_item == item and (not variant or r_variant == variant) and (not batch or r_batch == batch)
    )
    return round(float(base) / (_num(row, "conversion_factor", 1.0) or 1.0), 3)


def recalculate_expected(doc, row):
    _set(row, "expected_qty", expected_qty(doc, row))


def recalculate_all_expected(doc):
    """The server recalculates the read-only «Очікувалось» of every row at the save."""
    for row in _rows(doc):
        recalculate_expected(doc, row)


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
    _set(row, "bin", _default_bin(_get(doc, "warehouse")))
    recalculate_expected(doc, row)


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is not None:
        fill_row_by_item(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is None:
        return
    batch = _get(row, "batch")
    if batch and frappe.db.get_value("Item Batch", batch, "item") != _get(row, "item"):
        _set(row, "batch", None)
    recalculate_expected(doc, row)


@on_change(DOCTYPE, "inventory.batch")
def on_change_batch(doc, row=None):
    if row is not None:
        recalculate_expected(doc, row)


@on_change(DOCTYPE, "inventory.bin")
def on_change_bin(doc, row=None):
    """The bin comes from the picker or from the scanner (scan_bin); nothing else depends on it."""


def scan_bin(doc, row, barcode):
    """Scanner of the bin barcode: sets the bin of the current row (the bin of the warehouse of the order)."""
    found = frappe.db.get_value(
        "Storage Bin",
        {"barcode": (barcode or "").strip(), "warehouse": _get(doc, "warehouse"), "deletion_mark": 0, "is_group": 0},
        "name",
    )
    if not found:
        frappe.throw(f"Комірку зі штрихкодом „{barcode}“ не знайдено на складі „{_get(doc, 'warehouse')}“")
    _set(row, "bin", found)
    return found


def _serial_count_hint(doc, row):
    number = _get(row, "idx")
    count = sum(1 for s in _get(doc, SERIALS, []) or [] if _get(s, "inventory_row") == number)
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
    """The factor comes from the catalog of the item units; «Очікувалось» is shown in the units of the row."""
    if row is None:
        return
    _set(row, "conversion_factor", _row_factor(row))
    recalculate_expected(doc, row)
    _serial_count_hint(doc, row)


# ---------------------------------------------------------------- picking and scanner


def picking_items(doc):
    """Picking: only the items with a remainder in «Stock To Receive» for the basis."""
    basis = _get(doc, "basis_document")
    if not basis:
        return []
    return sorted({item for (item, _variant, _batch) in _remainders(basis, _get(doc, "warehouse") or _basis_warehouse(doc))})


def add_item(doc, item, item_variant=None, batch=None, uom=None):
    """Picking and scanner: the row of the same position gets `qty` + 1, otherwise a new row is added."""
    if item not in picking_items(doc):
        frappe.throw(f"Номенклатуру „{item}“ не очікується за документом „{_get(doc, 'basis_document')}“")
    for row in _rows(doc):
        if (
            _get(row, "item") == item
            and (_get(row, "item_variant") or None) == (item_variant or None)
            and (_get(row, "batch") or None) == (batch or None)
            and (not uom or _get(row, "uom") == uom)
        ):
            _set(row, "qty", _num(row, "qty") + 1)
            _serial_count_hint(doc, row)
            return row
    row = doc.append(TABLE, {"item": item})
    fill_row_by_item(doc, row)
    if item_variant:
        _set(row, "item_variant", item_variant)
    if batch:
        _set(row, "batch", batch)
    if uom:
        _set(row, "uom", uom)
        _set(row, "conversion_factor", _row_factor(row))
    recalculate_expected(doc, row)
    for idx, r in enumerate(_rows(doc), 1):
        r.idx = idx
    return row


def pick(doc, item, **kwargs):
    return add_item(doc, item, kwargs.get("item_variant"), kwargs.get("batch"), kwargs.get("uom"))


def add_by_barcode(doc, barcode):
    """Scanner of the item barcode: finds the position and adds it like the picking does."""
    found = frappe.db.get_value(
        "Item Barcode", {"barcode": barcode}, ["item", "item_variant", "batch", "uom"], as_dict=True
    )
    if not found:
        frappe.throw(f"Штрихкод „{barcode}“ не знайдено")
    return add_item(doc, found.item, found.item_variant, found.batch, found.uom)


def add_serial(doc, row, code):
    """Scanner (barcode / QR) of «Серійні номери»: adds the number to the row; it must belong to the item and be new
    to the document."""
    value = frappe.db.get_value("Serial Number", {"serial_number": code}, "name") or (
        code if frappe.db.exists("Serial Number", code) else None
    )
    if not value:
        frappe.throw(f"Серійний номер „{code}“ не знайдено")
    if frappe.db.get_value("Serial Number", value, "item") != _get(row, "item"):
        frappe.throw(f"Серійний номер „{value}“ не належить номенклатурі „{_get(row, 'item')}“")
    if value in {_get(s, "serial_number") for s in _get(doc, SERIALS, []) or []}:
        frappe.throw(f"Серійний номер „{value}“ вже є в документі")
    return doc.append(SERIALS, {"inventory_row": _get(row, "idx"), "serial_number": value})


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "inventory.item")
def item_choice(doc, row=None):
    filters = {"is_group": 0, "disabled": 0}
    items = picking_items(doc)
    if items:
        filters["name"] = ["in", items]
    return filters


@choice(DOCTYPE, "inventory.item_variant")
def item_variant_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    basis = _get(doc, "basis_document")
    if not (item and basis):
        return {"disabled": 0}
    names = {v for (i, v, _b) in _remainders(basis, _get(doc, "warehouse") or _basis_warehouse(doc)) if i == item and v}
    return {"disabled": 0, "name": ["in", sorted(names) or [""]]}


@choice(DOCTYPE, "inventory.batch")
def batch_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    basis = _get(doc, "basis_document")
    if not (item and basis):
        return {"disabled": 0}
    names = {b for (i, _v, b) in _remainders(basis, _get(doc, "warehouse") or _basis_warehouse(doc)) if i == item and b}
    return {"disabled": 0, "item": item, "name": ["in", sorted(names) or [""]]}


@choice(DOCTYPE, "inventory.bin")
def bin_choice(doc, row=None):
    return {"warehouse": _get(doc, "warehouse") or "", "deletion_mark": 0, "is_group": 0}


@choice(DOCTYPE, "serial_numbers.serial_number")
def serial_number_choice(doc, row=None):
    """The numbers entered in the basis, or new ones (not in stock yet); the ones already taken in the document are out."""
    number = _get(row, "inventory_row") if row is not None else None
    inventory = next((r for r in _rows(doc) if _get(r, "idx") == number), None)
    if inventory is None:
        return {"disabled": 0, "name": ["in", [""]]}
    from_basis = {value for _idx, value in _basis_serials(doc)}
    taken = {_get(s, "serial_number") for s in _get(doc, SERIALS, []) or [] if s is not row}
    names = []
    for name in frappe.get_all("Serial Number", filters={"item": _get(inventory, "item"), "disabled": 0}, pluck="name"):
        if name in taken:
            continue
        if name in from_basis or not _serial_in_stock(name):
            names.append(name)
    return {"item": _get(inventory, "item"), "disabled": 0, "name": ["in", names or [""]]}


def _serial_in_stock(serial_number):
    result = frappe.db.sql(
        "select coalesce(sum(qty), 0) "
        "from `tabSerial Numbers Stock` where serial_number = %s",
        (serial_number,),
    )
    return bool(result) and float(result[0][0]) > 0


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
    from beeone_app.company.settings import is_enabled

    read_only = hidden = False
    if field == "organization":
        hidden = not is_enabled("use_multiple_organizations")
    elif field == "warehouse":
        read_only = bool(_get(doc, "basis_document"))
    elif field in ("name", "owner", "counterparty", "rows_count", "total_base_qty", "expected_qty"):
        read_only = True
    return {"read_only": read_only, "hidden": hidden}


def column_state(doc, column):
    """Availability of a column of «Запаси» and «Серійні номери»: {"read_only": bool, "hidden": bool} (SKL-061)."""
    from beeone_app.company.settings import is_enabled

    read_only = hidden = False
    if column in ("idx", "expected_qty"):
        read_only = True
    elif column == "item_variant":
        hidden = not is_enabled("use_item_variants")
    elif column == "batch":
        hidden = not is_enabled("use_batches")
    elif column == "bin":
        warehouse = _get(doc, "warehouse")
        hidden = not (
            is_enabled("use_storage_bins") and warehouse and frappe.db.get_value("Business Unit", warehouse, "use_bins")
        )
    elif column in ("uom", "conversion_factor"):
        hidden = not is_enabled("use_multiple_uom")
    return {"read_only": read_only, "hidden": hidden}


def serials_state(doc):
    """The table «Серійні номери» is shown only with the option «ведеться облік за серійними номерами»."""
    from beeone_app.company.settings import is_enabled

    return {"read_only": False, "hidden": not is_enabled("use_serial_numbers")}


def read_only_fields(doc):
    fields = ("name", "owner", "counterparty", "warehouse", "rows_count", "total_base_qty")
    return [f for f in fields if field_state(doc, f)["read_only"]]


# ---------------------------------------------------------------- choice restrictions and checks (SKL-062)
# Source: docs/склад/прибутковий-ордер.md (Обмеження вибору, Перевірки; «Перевірки при записі і проведенні»).


def _title(warehouse):
    return frappe.db.get_value("Business Unit", warehouse, "title") or warehouse


def _item_name(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def _number(value):
    number = round(float(value or 0), 3)
    return str(int(number)) if number == int(number) else str(number)


def _basis_candidates(doc):
    """Posted documents of the basis type, of the organization and the warehouse, with a remainder above zero."""
    doctype = _get(doc, "basis_doctype")
    warehouse = _get(doc, "warehouse")
    if not (doctype and warehouse):
        return []
    from beeone_app.inventory.stock_queries import _conditions, _sum_by

    where, values = _conditions([("warehouse", warehouse), ("basis_document_type", doctype)])
    rows = _sum_by(REGISTER, ["basis_document"], where, values)
    names = [name for name, qty in rows if name and qty and qty > 0]
    if not names:
        return []
    meta = frappe.get_meta(doctype)
    filters = {"name": ["in", names], "docstatus": 1}
    organization = _get(doc, "organization")
    if organization and meta.has_field("organization"):
        filters["organization"] = organization
    return frappe.get_all(doctype, filters=filters, pluck="name")


@choice(DOCTYPE, "warehouse", message="Склад „{значення}“ не є ордерним")
def warehouse_choice(doc, row=None):
    return {"unit_type": "warehouse", "use_order_scheme": 1, "deletion_mark": 0}


@choice(DOCTYPE, "basis_document", message="За документом „{значення}“ немає очікуваного надходження на склад")
def basis_document_choice(doc, row=None):
    return {"name": ["in", _basis_candidates(doc) or [""]]}


@choice(DOCTYPE, "responsible")
def responsible_choice(doc, row=None):
    return {"state": ["!=", "dismissed"]}


def _check_header(doc, errors):
    for field, label in (("organization", "Організація"), ("warehouse", "Склад"), ("basis_document", "Документ-підстава")):
        if not _get(doc, field):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)
    warehouse = _get(doc, "warehouse")
    if not _is_order_warehouse(warehouse):
        errors.append(f"Склад „{_title(warehouse)}“ не є ордерним")
    responsible = _get(doc, "responsible")
    if responsible and frappe.db.get_value("Employee", responsible, "state") == "dismissed":
        errors.append(f"Співробітник „{responsible}“ звільнений")


def _check_basis(doc, errors):
    """The basis belongs to the organization and the warehouse of the order (on save)."""
    doctype, basis = _get(doc, "basis_doctype"), _get(doc, "basis_document")
    if not (doctype and basis) or not frappe.db.exists(doctype, basis):
        errors.append(f"Документ-підстава „{basis}“ не знайдено")
        return
    organization = _basis_value(doc, "organization")
    if (organization and organization != _get(doc, "organization")) or (
        _basis_warehouse(doc) and _basis_warehouse(doc) != _get(doc, "warehouse")
    ):
        errors.append(f"За документом „{basis}“ немає очікуваного надходження на склад „{_title(_get(doc, 'warehouse'))}“")


def _check_row_ownership(doc, row, no, errors):
    item = _get(row, "item")
    if not item:
        return
    name = _item_name(item)
    basis = _get(doc, "basis_document")
    expected_items = picking_items(doc)
    if basis and item not in expected_items:
        errors.append(f"Номенклатуру „{name}“ (рядок {no}) не очікується за документом „{basis}“")
    batch = _get(row, "batch")
    if batch:
        batch_item, batch_no = frappe.db.get_value("Item Batch", batch, ["item", "batch_no"]) or (None, None)
        if batch_item != item:
            errors.append(f"Партія „{batch_no or batch}“ не належить номенклатурі „{name}“ (рядок {no})")
    bin_ = _get(row, "bin")
    if bin_:
        owner, mark = frappe.db.get_value("Storage Bin", bin_, ["warehouse", "deletion_mark"]) or (None, 0)
        if owner != _get(doc, "warehouse") or mark:
            errors.append(f"Комірка „{bin_}“ не належить складу „{_title(_get(doc, 'warehouse'))}“ (рядок {no})")
    uom = _get(row, "uom")
    if uom:
        if _get(row, "uom_doctype") == "Item UOM":
            owner = frappe.db.get_value("Item UOM", uom, "item")
        else:
            owner = item if uom == frappe.db.get_value("Item", item, "stock_uom") else None
        if owner != item:
            errors.append(f"Одиниця „{uom}“ не належить номенклатурі „{name}“ (рядок {no})")


def _check_serial_ownership(doc, errors):
    rows = {_get(r, "idx"): r for r in _rows(doc)}
    for serial in _get(doc, SERIALS, []) or []:
        value = _get(serial, "serial_number")
        row = rows.get(_get(serial, "inventory_row"))
        if not value or row is None:
            continue
        if frappe.db.get_value("Serial Number", value, "item") != _get(row, "item"):
            errors.append(f"Серійний номер „{value}“ не належить номенклатурі „{_item_name(_get(row, 'item'))}“")


def check_save(doc):
    """Save: required header fields, order warehouse, basis of the organization and warehouse, ownership of rows."""
    errors = []
    _check_header(doc, errors)
    _check_basis(doc, errors)
    for no, row in enumerate(_rows(doc), 1):
        _check_row_ownership(doc, row, no, errors)
    _check_serial_ownership(doc, errors)
    _throw(errors)


def _throw(errors):
    if errors:
        frappe.throw("<br>".join(errors), frappe.ValidationError)


def _check_qty(doc, rows, errors):
    """`qty` > 0 and not above the remainder of the basis (base units, shared by the rows of one position)."""
    basis = _get(doc, "basis_document")
    remainders = _remainders(basis, _get(doc, "warehouse") or _basis_warehouse(doc)) if basis else {}
    used = {}
    for no, row in enumerate(rows, 1):
        item = _get(row, "item")
        if not item:
            errors.append(f"У рядку {no} не заповнено номенклатуру")
            continue
        qty = _num(row, "qty")
        if qty <= 0:
            errors.append(f"У рядку {no} кількість має бути більшою за нуль")
            continue
        factor = _num(row, "conversion_factor", 1.0) or 1.0
        variant, batch = _get(row, "item_variant") or None, _get(row, "batch") or None
        have = sum(
            q
            for (r_item, r_variant, r_batch), q in remainders.items()
            if r_item == item and (not variant or r_variant == variant) and (not batch or r_batch == batch)
        )
        key = (item, variant, batch)
        before = used.get(key, 0.0)
        used[key] = before + qty * factor
        if used[key] > have + 1e-9:
            available = max(have - before, 0.0) / factor
            errors.append(f"Кількість „{_item_name(item)}“ у рядку {no} більша за очікувану ({_number(available)})")


def _check_bins(doc, rows, errors):
    warehouse = _get(doc, "warehouse")
    if not (warehouse and frappe.db.get_value("Business Unit", warehouse, "use_bins")):
        return
    for no, row in enumerate(rows, 1):
        if not _get(row, "bin"):
            errors.append(f"Не заповнено колонку „Комірка“ у рядку {no}")


def _check_serials(doc, rows, errors):
    from beeone_app.company.settings import is_enabled

    counts, seen = {}, set()
    for serial in _get(doc, SERIALS, []) or []:
        value = _get(serial, "serial_number")
        number = _get(serial, "inventory_row")
        counts[number] = counts.get(number, 0) + 1
        if value in seen:
            errors.append(f"Серійний номер „{value}“ вже є в документі")
        seen.add(value)
    tracked = is_enabled("use_serial_numbers")
    for no, row in enumerate(rows, 1):
        number = _get(row, "idx") or no
        count = counts.get(number, 0)
        required = tracked and _get(row, "item") and frappe.db.get_value("Item", row.item, "use_serial_numbers")
        if not (count or required):
            continue
        expected = _num(row, "qty") * _num(row, "conversion_factor", 1.0)
        if abs(count - expected) > 1e-9:
            errors.append(
                f"Кількість серійних номерів ({count}) має збігатися з кількістю в рядку {no} ({_number(expected)})"
            )


def check_period(doc, errors):
    from frappe.beeone.registers import posting

    if posting.period_locked(doc):
        errors.append("Дата документа в закритому періоді")


def check_post(doc):
    """Posting: a non-empty list, `qty` > 0 and within the expected, bins of an address warehouse, serials, dates."""
    rows = _rows(doc)
    errors = []
    basis = _get(doc, "basis_document")
    if basis and not _remainders(basis, _get(doc, "warehouse") or _basis_warehouse(doc)):
        errors.append(f"За документом „{basis}“ немає очікуваного надходження на склад „{_title(_get(doc, 'warehouse'))}“")
    if not rows:
        errors.append("Не заповнено список „Запаси“")
    else:
        _check_qty(doc, rows, errors)
        _check_bins(doc, rows, errors)
        _check_serials(doc, rows, errors)
    basis_date = _basis_value(doc, "posting_date")
    if basis_date and str(_get(doc, "posting_date"))[:10] < str(basis_date)[:10]:
        errors.append("Прийом раніше за оформлення надходження")
    check_period(doc, errors)
    _throw(errors)
