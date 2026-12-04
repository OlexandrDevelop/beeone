# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Warehouse Receipt Order document, «Прибутковий ордер на склад» (SKL-059): structure, numbering, rights.

Header and row behavior, checks and posting are added by SKL-060…SKL-064; the checks on save and posting are SKL-062.
SKL-063: the movements of the registers «Запаси на складах», «Запаси до отримання», «Серійні номери в запасах»
(docs/склад/прибутковий-ордер.md, «Рухи по регістрах», «Скасування проведення і повторне проведення»).
SKL-061: «Очікувалось» (expected_qty) is read-only and is recalculated by the server at every save.
"""

import frappe
from frappe import _

from frappe.beeone.registers import posting
from frappe.utils import flt

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ПО"
IN_WAREHOUSES = "Stock In Warehouses"
TO_RECEIVE = "Stock To Receive"
SERIAL_STOCK = "Serial Numbers Stock"
MOVEMENT_REGISTERS = [IN_WAREHOUSES, TO_RECEIVE, SERIAL_STOCK]
USED_MESSAGE = "Запаси за документом уже використано"
PERIOD_MESSAGE = "Дата документа в закритому періоді"
EPSILON = 1e-9
BASIS_DOCUMENT_TYPES = ("Purchase Receipt", "Stock Transfer", "Customer Return", "Stock Surplus")


class WarehouseReceiptOrder(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        if self.basis_doctype and self.basis_doctype not in BASIS_DOCUMENT_TYPES:
            frappe.throw(
                _("Basis document type {0} is not allowed").format(self.basis_doctype),
                frappe.ValidationError,
            )

        if self.docstatus != 1:
            # a posted order has already closed its own part of the expected remainder: its figures stay as they were
            from beeone_app.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_form import (
                recalculate_all_expected,
            )

            recalculate_all_expected(self)

        from beeone_app.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_form import check_save

        check_save(self)

    def before_submit(self):
        from beeone_app.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_form import check_post

        check_post(self)
        ensure_movement_registers()

    def before_update_after_submit(self):
        # editing a posted order in place (П17): the movements are rewritten by the platform
        if posting.period_locked(self):
            frappe.throw(PERIOD_MESSAGE)

    def make_movements(self):
        return collect_movements(self)

    def check_balances(self):
        """SKL-013/014/016 controls over the movements; a posted order may not leave a negative balance of its bins."""
        from beeone_app.inventory import balances

        movements = self._collect_movements()
        balances.check_bin_stock(self, movements)
        balances.check_to_receive(self, movements)
        balances.check_serials(self, movements)
        prior = self.get_doc_before_save()
        first_posting = self.docstatus == 1 and prior is not None and prior.docstatus == 0
        if not first_posting:
            _check_not_used(movements)

    def before_cancel(self):
        from beeone_app.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_form import check_period

        errors = []
        check_period(self, errors)
        if errors:
            frappe.throw("<br>".join(errors), frappe.ValidationError)


# ---------------------------------------------------------------- movements (SKL-063)


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Warehouse Receipt Order")
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Warehouse Receipt Order", wanted)


def on_doctype_update():
    ensure_movement_registers()


def _base_qty(row):
    return round(flt(row.get("qty")) * (flt(row.get("conversion_factor")) or 1.0), 6)


def collect_movements(doc):
    """Receipt into the bin, closing of the expected receipt and receipt of the serial numbers (base units)."""
    organization, warehouse = doc.get("organization"), doc.get("warehouse")
    in_warehouses, to_receive, serial_stock = [], [], []
    rows = list(doc.get("inventory") or [])
    for no, row in enumerate(rows, 1):
        qty = _base_qty(row)
        if not row.get("item") or not qty:
            continue
        dims = {
            "organization": organization,
            "warehouse": warehouse,
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "line_no": no,
        }
        in_warehouses.append({**dims, "bin": row.get("bin") or None, "qty": qty, "direction": "receipt"})
        to_receive.append(
            {
                **dims,
                "basis_document_type": doc.get("basis_doctype"),
                "basis_document": doc.get("basis_document"),
                "qty": -qty,
                "direction": "expense",
            }
        )
    by_number = {int(row.get("idx") or no): row for no, row in enumerate(rows, 1)}
    for serial in doc.get("serial_numbers") or []:
        number = int(serial.get("inventory_row") or 0)
        row = by_number.get(number)
        if not serial.get("serial_number") or row is None or not _base_qty(row):
            continue
        serial_stock.append(
            {
                "organization": organization,
                "serial_number": serial.serial_number,
                "warehouse": warehouse,
                "bin": row.get("bin") or None,
                "state": "in_stock",
                "qty": 1,
                "direction": "receipt",
                "line_no": number,
            }
        )
    return {IN_WAREHOUSES: in_warehouses, TO_RECEIVE: to_receive, SERIAL_STOCK: serial_stock}


def _check_not_used(movements):
    """Unposting or lowering a posted order: the balance of its bins is not below 0, else the stock is already used."""
    dimensions = ("organization", "warehouse", "bin", "item", "item_variant", "batch")
    keys = {tuple((row.get(d) or None) for d in dimensions) for row in movements.get(IN_WAREHOUSES) or []}
    for values in keys:
        where, args = [], []
        for field, value in zip(dimensions, values, strict=True):
            if value:
                where.append(f"`{field}` = %s")
                args.append(value)
            else:
                where.append(f"coalesce(`{field}`, '') = ''")
        result = frappe.db.sql(
            f"select coalesce(sum(`qty`), 0) from `tab{IN_WAREHOUSES}` where {' and '.join(where)}",  # noqa: S608
            args,
        )
        if flt(result[0][0]) < -EPSILON:
            frappe.throw(USED_MESSAGE, frappe.ValidationError)


# ---------------------------------------------------------------- creation on the basis, receipt status (SKL-064)

NOT_RECEIVED, PARTIAL, FULL = "not_received", "partial", "full"
RECEIPT_STATUS_LABELS = {NOT_RECEIVED: "Не отримано", PARTIAL: "Отримано частково", FULL: "Отримано повністю"}
EPSILON_QTY = 1e-9


def _basis_totals(basis_doctype, basis_name, warehouse):
    """(remainder, accepted) of the expected receipt of the basis in the register «Stock To Receive», base units."""
    result = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(case when `direction` = 'expense' then -`qty` else 0 end), 0) "  # noqa: S608
        f"from `tab{TO_RECEIVE}` where `warehouse` = %s and `basis_document_type` = %s and `basis_document` = %s",
        (warehouse, basis_doctype, basis_name),
    )
    return (flt(result[0][0]), flt(result[0][1])) if result else (0.0, 0.0)


def _basis_receiver_warehouse(basis_doctype, basis_name):
    from beeone_app.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_form import (
        BASIS_WAREHOUSE_FIELD,
    )

    field = BASIS_WAREHOUSE_FIELD.get(basis_doctype, "warehouse")
    if not frappe.get_meta(basis_doctype).has_field(field):
        return None
    return frappe.db.get_value(basis_doctype, basis_name, field)


def receipt_status(basis_doctype, basis_name):
    """«Не отримано» / «Отримано частково» / «Отримано повністю» of a posted basis; None for a non-order warehouse."""
    if basis_doctype not in BASIS_DOCUMENT_TYPES or not basis_name or not frappe.db.exists(basis_doctype, basis_name):
        return None
    if frappe.db.get_value(basis_doctype, basis_name, "docstatus") != 1:
        return None
    warehouse = _basis_receiver_warehouse(basis_doctype, basis_name)
    if not warehouse or not frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"):
        return None
    remainder, accepted = _basis_totals(basis_doctype, basis_name, warehouse)
    if remainder <= EPSILON_QTY:
        return FULL if accepted > EPSILON_QTY else None
    return PARTIAL if accepted > EPSILON_QTY else NOT_RECEIVED


@frappe.whitelist()
def make_from_basis(source_doctype, source_name):
    """А24: an unsaved Warehouse Receipt Order with the remainder of the expected receipt of the basis."""
    if source_doctype not in BASIS_DOCUMENT_TYPES:
        frappe.throw(_("Basis document type {0} is not allowed").format(source_doctype), frappe.ValidationError)
    basis = frappe.get_doc(source_doctype, source_name)
    if basis.docstatus != 1:
        frappe.throw(f"Документ-підстава „{source_name}“ не проведений", frappe.ValidationError)
    warehouse = _basis_receiver_warehouse(source_doctype, source_name)
    if not warehouse or not frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"):
        frappe.throw(f"Склад підстави „{warehouse or ''}“ не є ордерним", frappe.ValidationError)
    remainder, _accepted = _basis_totals(source_doctype, source_name, warehouse)
    if remainder <= EPSILON_QTY:
        frappe.throw(f"Немає очікуваного надходження за документом „{source_name}“", frappe.ValidationError)

    from beeone_app.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_form import (
        on_create_warehouse_receipt_order,
    )

    doc = frappe.new_doc("Warehouse Receipt Order")
    doc.basis_doctype = source_doctype
    doc.basis_document = source_name
    on_create_warehouse_receipt_order(doc)
    return doc


def basis_onload(doc, method=None):
    """The button «Створити на підставі › Прибутковий ордер» of a basis form: an order warehouse, not fully received."""
    status = receipt_status(doc.doctype, doc.name) if doc.docstatus == 1 else None
    doc.set_onload("warehouse_receipt_order", status in (NOT_RECEIVED, PARTIAL))
    doc.set_onload("receipt_status", status)
