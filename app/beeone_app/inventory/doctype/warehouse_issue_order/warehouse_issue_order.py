# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Warehouse Issue Order document, «Видатковий ордер зі складу» (SKL-067): structure, numbering, rights.

Header and row behavior is in warehouse_issue_order_form.py (SKL-068, SKL-069); the checks on save and on posting are
here (SKL-070); the movements are SKL-071 (end of this file). Source: docs/склад/видатковий-ордер.md («Перевірки при записі і проведенні»).
"""

import frappe
from frappe import _
from frappe.beeone.registers import posting
from frappe.utils import flt

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ВО"
BASIS_DOCUMENT_TYPES = ("Sales Shipment", "Stock Transfer", "Supplier Return", "Stock Write-off")


class WarehouseIssueOrder(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        if self.basis_document_type and self.basis_document_type not in BASIS_DOCUMENT_TYPES:
            frappe.throw(
                _("Basis document type {0} is not allowed").format(self.basis_document_type),
                frappe.ValidationError,
            )

        check_save(self)

    def before_submit(self):
        ensure_movement_registers()
        check_post(self)

    def before_update_after_submit(self):
        ensure_movement_registers()

    def make_movements(self):
        return movements(self)

    def check_balances(self):
        """Control of the registers after the movements are written: bins (SKL-013), to ship (SKL-014), serials (SKL-016)."""
        from beeone_app.inventory import balances

        rows = self._collect_movements()
        balances.check_bin_stock(self, rows)
        balances.check_to_ship(self, rows)
        balances.check_serials(self, rows)

    def before_cancel(self):
        ensure_movement_registers()
        errors = []
        check_period(self, errors)
        _throw(errors)


# ---------------------------------------------------------------- checks on save and on posting (SKL-070)

TABLE = "inventory"
SERIAL_TABLE = "serial_numbers"
HEADER_LABELS = (("organization", "Організація"), ("warehouse", "Склад"), ("basis_document", "Документ-підстава"))


def _form():
    from beeone_app.inventory.doctype.warehouse_issue_order import warehouse_issue_order_form as form

    return form


def _throw(errors):
    if errors:
        frappe.throw("<br>".join(errors), frappe.ValidationError)


def _number(value):
    number = round(flt(value), 3)
    return str(int(number)) if number == int(number) else str(number)


def _item_name(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def _unit_title(unit):
    return frappe.db.get_value("Business Unit", unit, "title") or unit


def _bin_code(bin_):
    return frappe.db.get_value("Storage Bin", bin_, "code") or bin_


def _factor(row):
    return flt(row.get("conversion_factor")) or 1.0


def _basis_label(doc):
    return doc.get("basis_document")


def _basis_moment(doc):
    """Date and time of the basis document, or (None, None)."""
    doctype, name = doc.get("basis_document_type"), doc.get("basis_document")
    if not doctype or not name or not frappe.db.exists(doctype, name):
        return None, None
    meta = frappe.get_meta(doctype)
    date = frappe.db.get_value(doctype, name, "posting_date") if meta.has_field("posting_date") else None
    time = frappe.db.get_value(doctype, name, "posting_time") if meta.has_field("posting_time") else None
    return date, time


def check_period(doc, errors):
    if posting.period_locked(doc):
        errors.append("Дата документа в закритому періоді")


def _check_header(doc):
    for field, label in HEADER_LABELS:
        if not doc.get(field):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)
    if not frappe.db.get_value("Business Unit", doc.warehouse, "use_order_scheme"):
        frappe.throw(f"Склад „{_unit_title(doc.warehouse)}“ не є ордерним", frappe.ValidationError)


def _check_basis(doc, errors):
    candidates = _form().basis_candidates(doc)
    if doc.get("basis_document") in candidates.get(doc.get("basis_document_type"), []):
        return
    # a posted order has closed its own part of the expected balance: its own movements keep the basis valid
    if doc.get("name") and frappe.db.exists(
        "Stock To Ship", {"registrar_type": doc.doctype, "registrar": doc.name, "basis_document": doc.basis_document}
    ):
        return
    errors.append(
        f"За документом „{_basis_label(doc)}“ немає очікуваного відвантаження зі складу „{_unit_title(doc.warehouse)}“"
    )


def _check_row_owners(doc, row, no, allowed, errors):
    if not row.get("item"):
        return
    name = _item_name(row.item)
    if allowed is not None and not any(k[0] == row.item for k in allowed):
        errors.append(
            f"Номенклатуру „{name}“ (рядок {no}) не оформлено до відвантаження за документом „{_basis_label(doc)}“"
        )
    if row.get("batch"):
        batch_item, batch_no = frappe.db.get_value("Item Batch", row.batch, ["item", "batch_no"]) or (None, None)
        if batch_item != row.item or (
            allowed is not None and not any(k[0] == row.item and k[2] == row.batch for k in allowed)
        ):
            errors.append(f"Партія „{batch_no or row.batch}“ не належить номенклатурі „{name}“ (рядок {no})")
    if row.get("bin") and frappe.db.get_value("Storage Bin", row.bin, "warehouse") != doc.warehouse:
        errors.append(f"Комірка „{_bin_code(row.bin)}“ не належить складу „{_unit_title(doc.warehouse)}“ (рядок {no})")
    if row.get("uom_doctype") == "Item UOM" and row.get("uom"):
        values = frappe.db.get_value("Item UOM", row.uom, ["item", "uom", "conversion_factor"], as_dict=True)
        if values:
            if values.item != row.item:
                uom_name = frappe.db.get_value("UOM", values.uom, "uom_name") or values.uom
                errors.append(f"Одиниця „{uom_name}“ не належить номенклатурі „{name}“ (рядок {no})")
            else:
                row.conversion_factor = values.conversion_factor or 1


def check_save(doc):
    """Save: required header fields, order warehouse, basis of the organization and warehouse, owners of the row values."""
    _check_header(doc)
    errors = []
    _check_basis(doc, errors)
    form = _form()
    allowed = form._shipping_balance(doc) if not errors else None
    if allowed is not None and not allowed and doc.get("name"):
        allowed = None  # fully shipped by this very order: the rows of a posted order are not narrowed again
    for no, row in enumerate(doc.get(TABLE) or [], 1):
        _check_row_owners(doc, row, no, allowed, errors)
    _throw(errors)


def _shipped_limit(balance, row):
    """Balance of «Stock To Ship» for the position of the row; a variant or batch not set in the row does not narrow it."""
    return sum(
        qty
        for (item, variant, batch), qty in balance.items()
        if item == row.item
        and (not row.get("item_variant") or variant == row.item_variant)
        and (not row.get("batch") or batch == row.batch)
    )


def _check_quantities(doc, rows, errors):
    form = _form()
    balance = form._shipping_balance(doc)
    used = {}
    bin_used = {}
    for no, row in enumerate(rows, 1):
        if not row.get("item"):
            errors.append(f"Не заповнено поле „Номенклатура“ (рядок {no})")
            continue
        name = _item_name(row.item)
        if flt(row.get("qty")) <= 0:
            errors.append(f"Кількість „{name}“ у рядку {no} має бути більшою за нуль")
            continue
        base = flt(row.qty) * _factor(row)
        key = (row.item, row.get("item_variant") or None, row.get("batch") or None)
        used[key] = used.get(key, 0.0) + base
        limit = _shipped_limit(balance, row)
        if used[key] - limit > 1e-9:
            errors.append(f"Кількість „{name}“ у рядку {no} більша за оформлену ({_number(limit / _factor(row))})")
            continue
        if not row.get("bin"):
            if frappe.db.get_value("Business Unit", doc.warehouse, "use_bins"):
                errors.append(f"Не заповнено комірку „{name}“ (рядок {no})")
            continue
        have = form._bin_balances(doc, row).get(row.bin, 0.0)
        bin_key = (row.bin,) + key
        bin_used[bin_key] = bin_used.get(bin_key, 0.0) + base
        if bin_used[bin_key] - have > 1e-9:
            errors.append(
                f"Недостатньо залишку „{name}“ у комірці „{_bin_code(row.bin)}“: "
                f"потрібно {_number(bin_used[bin_key] / _factor(row))}, є {_number(have / _factor(row))}"
            )


def _check_serials(doc, rows, errors):
    form = _form()
    serials = list(doc.get(SERIAL_TABLE) or [])
    seen = set()
    for s in serials:
        number = s.get("serial_number")
        if number in seen:
            errors.append(f"Серійний номер „{number}“ повторюється в документі")
        seen.add(number)
    for no, row in enumerate(rows, 1):
        if not row.get("item"):
            continue
        mine = [s for s in serials if s.get("inventory_row") == no]
        tracked = frappe.db.get_value("Item", row.item, "use_serial_numbers")
        if not mine and not tracked:
            continue
        expected = flt(row.get("qty")) * _factor(row)
        if abs(len(mine) - expected) > 1e-9:
            errors.append(
                f"Кількість серійних номерів ({len(mine)}) у рядку {no} має дорівнювати {_number(expected)}"
            )
        for s in mine:
            number = s.get("serial_number")
            title = frappe.db.get_value("Serial Number", number, ["serial_number", "item"], as_dict=True)
            label = title.serial_number if title else number
            if title and title.item != row.item:
                errors.append(f"Серійний номер „{label}“ не належить номенклатурі „{_item_name(row.item)}“ (рядок {no})")
            elif not form._serial_in_place(doc, number, row.get("bin") or None):
                errors.append(f"Серійний номер „{label}“ відсутній у комірці „{_bin_code(row.bin) if row.get('bin') else ''}“")


def _check_date(doc, errors):
    date, time = _basis_moment(doc)
    if not date:
        return
    mine = (str(doc.posting_date)[:10], str(doc.get("posting_time") or "00:00:00"))
    theirs = (str(date)[:10], str(time or "00:00:00"))
    if mine < theirs:
        errors.append("Відвантаження раніше за оформлення відвантаження")


def check_post(doc):
    """Posting: a non-empty list, `qty` > 0 and ≤ issued, enough bin balance, bin for address storage, serial numbers, dates."""
    rows = list(doc.get(TABLE) or [])
    errors = []
    if not rows:
        errors.append("Не заповнено список „Запаси“")
    else:
        _check_quantities(doc, rows, errors)
        _check_serials(doc, rows, errors)
    _check_date(doc, errors)
    check_period(doc, errors)
    _throw(errors)


# ---------------------------------------------------------------- movements of the registers (SKL-071)

IN_WAREHOUSES = "Stock In Warehouses"
TO_SHIP = "Stock To Ship"
SERIAL_STOCK = "Serial Numbers Stock"
MOVEMENT_REGISTERS = [IN_WAREHOUSES, TO_SHIP, SERIAL_STOCK]


def on_doctype_update():
    ensure_movement_registers()


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; the registers must exist). It does not write «Stock»."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Warehouse Issue Order")
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Warehouse Issue Order", wanted)


def movements(doc):
    """{register: rows}: expense from the bin, closing of the expected shipment, expense of the serial numbers.

    The quantity is in base units (`qty × conversion_factor`); an expense is a negative quantity, as in the other
    documents. Rows with a zero quantity and rows without an item are not written. Cancelling removes the rows and
    editing a posted order rewrites them: the platform does both from this result.
    """
    rows = list(doc.get(TABLE) or [])
    in_warehouses, to_ship, serials = [], [], []
    for no, row in enumerate(rows, 1):
        qty = flt(row.get("qty")) * _factor(row)
        if not row.get("item") or not qty:
            continue
        common = {
            "organization": doc.organization,
            "warehouse": doc.warehouse,
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "qty": -qty,
            "direction": "expense",
            "line_no": no,
        }
        in_warehouses.append({**common, "bin": row.get("bin") or None})
        to_ship.append(
            {**common, "basis_document_type": doc.basis_document_type, "basis_document": doc.basis_document}
        )
    for serial in doc.get(SERIAL_TABLE) or []:
        index = int(serial.get("inventory_row") or 0)
        if not serial.get("serial_number") or not 0 < index <= len(rows):
            continue
        row = rows[index - 1]
        if not row.get("item") or not flt(row.get("qty")) * _factor(row):
            continue
        serials.append(
            {
                "organization": doc.organization,
                "serial_number": serial.serial_number,
                "warehouse": doc.warehouse,
                "bin": row.get("bin") or None,
                "state": "in_stock",
                "qty": -1,
                "direction": "expense",
                "line_no": index,
            }
        )
    return {IN_WAREHOUSES: in_warehouses, TO_SHIP: to_ship, SERIAL_STOCK: serials}


# ---------------------------------------------------------------- create on the basis (SKL-072)

STATUS_LABELS = {"not_shipped": "Не відвантажено", "partial": "Відвантажено частково", "full": "Відвантажено повністю"}


def _basis_warehouse(basis_doctype, basis_name):
    """The issuing warehouse of the basis: the sender of a Stock Transfer, else `warehouse`."""
    field = _form().BASIS_WAREHOUSE_FIELD.get(basis_doctype, "warehouse")
    return frappe.db.get_value(basis_doctype, basis_name, field)


def _order_warehouse(warehouse):
    from beeone_app.company.settings import order_scheme_applies

    return order_scheme_applies(warehouse)


def _register_sums(basis_doctype, basis_name, warehouse):
    """(registered, balance) of «Stock To Ship» of the basis: all receipts into the register and the signed rest."""
    rows = frappe.get_all(
        "Stock To Ship",
        filters={"basis_document_type": basis_doctype, "basis_document": basis_name, "warehouse": warehouse},
        fields=["qty", "direction"],
    )
    registered = sum(flt(r.qty) for r in rows if r.direction != "expense")
    return registered, sum(flt(r.qty) for r in rows)


def shipment_status(basis_doctype, basis_name):
    """`not_shipped` / `partial` / `full` for a posted basis of an order warehouse; `None` otherwise (nothing to ship)."""
    if basis_doctype not in BASIS_DOCUMENT_TYPES or not frappe.db.exists(basis_doctype, basis_name):
        return None
    if frappe.db.get_value(basis_doctype, basis_name, "docstatus") != 1:
        return None
    warehouse = _basis_warehouse(basis_doctype, basis_name)
    if not _order_warehouse(warehouse):
        return None
    registered, balance = _register_sums(basis_doctype, basis_name, warehouse)
    if registered <= 0:
        return None
    if balance <= 1e-9:
        return "full"
    return "not_shipped" if abs(balance - registered) <= 1e-9 else "partial"


def shipment_status_label(basis_doctype, basis_name):
    return STATUS_LABELS.get(shipment_status(basis_doctype, basis_name))


def can_create_from_basis(basis_doctype, basis_name):
    """The command «Створити на підставі › Видатковий ордер» is offered: posted basis, order warehouse, not fully shipped."""
    return shipment_status(basis_doctype, basis_name) in ("not_shipped", "partial")


def set_onload(doc, method=None):
    """Form flag `__onload.issue_order.can_create` for the button of the basis (the registry `onload_flag`)."""
    if doc.get("docstatus") == 1 and doc.doctype in BASIS_DOCUMENT_TYPES:
        doc.set_onload("issue_order", {"can_create": can_create_from_basis(doc.doctype, doc.name)})


@frappe.whitelist()
def make_from_basis(source_doctype, source_name):
    """Unsaved Warehouse Issue Order on one posted basis, filled by A25 with the balance of «Stock To Ship»."""
    if source_doctype not in BASIS_DOCUMENT_TYPES:
        frappe.throw(_("Basis document type {0} is not allowed").format(source_doctype), frappe.ValidationError)
    basis = frappe.get_doc(source_doctype, source_name)
    if basis.docstatus != 1:
        frappe.throw(f"Документ „{basis.name}“ не проведений")
    warehouse = _basis_warehouse(source_doctype, source_name)
    if not _order_warehouse(warehouse):
        frappe.throw(f"Склад „{_unit_title(warehouse)}“ не є ордерним")
    if not can_create_from_basis(source_doctype, source_name):
        frappe.throw(f"Немає оформленого відвантаження за документом „{basis.name}“")

    doc = frappe.new_doc("Warehouse Issue Order")
    doc.basis_document_type = source_doctype
    doc.basis_document = source_name
    doc.organization = basis.get("organization")
    doc.warehouse = warehouse
    if basis.get("counterparty"):
        doc.counterparty = basis.counterparty
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    _form().fill_by_basis(doc)
    return doc
