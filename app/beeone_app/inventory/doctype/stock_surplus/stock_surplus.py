# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Stock Surplus document, «Оприбуткування запасів» (SKL-028): structure, numbering, rights.

Header and row behavior (SKL-029, SKL-030), the checks (SKL-031); the movements of the registers are SKL-032.
Source: docs/склад/оприбуткування-запасів.md («Рухи по регістрах», «Скасування проведення і повторне проведення»).
"""

import frappe
from frappe.beeone.registers import posting
from frappe.utils import flt, getdate, nowdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ОП"
DOCTYPE = "Stock Surplus"
TABLE = "inventory"
SERIALS = "serial_numbers"
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
TO_RECEIVE = "Stock To Receive"
SERIAL_STOCK = "Serial Numbers Stock"
INCOME = "Income Expense"
MOVEMENT_REGISTERS = [STOCK, IN_WAREHOUSES, TO_RECEIVE, SERIAL_STOCK, INCOME]
USED_MESSAGE = "Запаси за документом уже використано"
PERIOD_MESSAGE = "Дата документа в закритому періоді"
EPSILON = 1e-9


class StockSurplus(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_submit(self):
        from beeone_app.inventory.doctype.stock_surplus import stock_surplus_form as form

        form.check_on_post(self)
        ensure_movement_registers()
        self._create_references()

    def before_update_after_submit(self):
        # editing a posted document in place (П17): the movements are rewritten by the platform
        _check_period(self)
        self._create_references()

    def before_cancel(self):
        _check_period(self)

    def make_movements(self):
        from beeone_app.finance.management_documents import with_management

        return with_management(self, collect_movements(self))

    def check_balances(self):
        """SKL-012/013/014/016 controls over the movements; a posted document may not leave a negative balance of its own stock."""
        from beeone_app.inventory import balances

        movements = self._collect_movements()
        balances.check_stock(self, movements)
        balances.check_bin_stock(self, movements)
        balances.check_to_receive(self, movements)
        balances.check_serials(self, movements)
        prior = self.get_doc_before_save()
        first_posting = self.docstatus == 1 and prior is not None and prior.docstatus == 0
        # a repost is controlled by its new movements (check_stock above), not as an unposting
        if not first_posting and not self.flags.get("reposting"):
            _check_not_used(movements)

    def _create_references(self):
        """The new batch of an empty `batch` (before the movements) and the serial number records."""
        _create_batches(self)
        _create_serials(self)

    def validate(self):
        from beeone_app.inventory.doctype.stock_surplus import stock_surplus_form as form

        # SKL-031: required fields, ownership of the references, amount = qty × price (checked before it is rewritten)
        form.check_header(self)
        form.check_rows(self)
        # SKL-030: serial numbers refer only to the rows with the serial accounting; the amounts and the total are recalculated
        form.validate_serial_rows(self)
        for row in self.get("inventory") or []:
            row.amount = round(float(row.qty or 0) * float(row.price or 0), 2)
        form.calc_stock_surplus_totals(self)


# ---------------------------------------------------------------- movements (SKL-032)


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()


def _check_period(doc):
    if posting.period_locked(doc):
        frappe.throw(PERIOD_MESSAGE)


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _base_qty(row):
    return round(flt(row.get("qty")) * (flt(row.get("conversion_factor")) or 1.0), 6)


def _order_warehouse(doc):
    warehouse = doc.get("warehouse")
    return bool(warehouse) and bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


def _uses_batches(item):
    return bool(frappe.db.get_value("Item", item, "use_batches"))


def _create_batches(doc):
    """A row with an empty batch of an item accounted by batches gets a new batch (date of the document); the id is written back."""
    created = {}
    date = str(doc.get("posting_date") or nowdate())[:10]
    for row in _rows(doc):
        item = row.get("item")
        if not item or row.get("batch") or not _uses_batches(item):
            continue
        if item not in created:
            batch = frappe.new_doc("Item Batch")
            batch.item = item
            batch.batch_no = f"Партія {doc.name} від {getdate(date).strftime('%d.%m.%Y')}"
            # the date of the batch is the date of the document; the catalog forbids a date in the future
            if getdate(date) <= getdate(nowdate()):
                batch.manufacturing_date = date
            batch.insert(ignore_permissions=True)
            created[item] = batch.name
        row.batch = created[item]


def _serial_name(item, variant, text):
    filters = {"item": item, "serial_number": text}
    filters["item_variant"] = variant if variant else ["is", "not set"]
    return frappe.db.get_value("Serial Number", filters, "name")


def _serial_rows(doc):
    """[(row, text, row number)] of the serial table: the row of «Запаси» (`inventory_row` is its `idx`) and the typed number."""
    by_number = {int(row.get("idx") or no): row for no, row in enumerate(_rows(doc), 1)}
    result = []
    for serial in doc.get(SERIALS) or []:
        text = str(serial.get("serial_text") or "").strip()
        number = int(serial.get("inventory_row") or 0)
        if text and number in by_number:
            result.append((by_number[number], text, number))
    return result


def _create_serials(doc):
    """Records of the serial catalog for the typed numbers (the item and the variant of the row); existing ones are reused."""
    for row, text, _number in _serial_rows(doc):
        item, variant = row.get("item"), row.get("item_variant") or None
        if _serial_name(item, variant, text):
            continue
        serial = frappe.new_doc("Serial Number")
        serial.item = item
        serial.item_variant = variant
        serial.batch = row.get("batch") or None
        serial.serial_number = text
        serial.insert(ignore_permissions=True)


def collect_movements(doc):
    """Receipt of the stock into the registers by the rows with a non-zero quantity (base units)."""
    organization, warehouse = doc.get("organization"), doc.get("warehouse")
    order_scheme = _order_warehouse(doc)
    stock, in_warehouses, to_receive, serial_stock = [], [], [], []
    for no, row in enumerate(_rows(doc), 1):
        qty = _base_qty(row)
        if not row.get("item") or not qty:
            continue
        dims = {
            "organization": organization,
            "warehouse": warehouse,
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "qty": qty,
            "direction": "receipt",
            "line_no": no,
        }
        stock.append({**dims, "customer_order": None, "production_order": None, "amount": round(flt(row.get("amount")), 2)})
        if order_scheme:
            to_receive.append({**dims, "basis_document_type": DOCTYPE, "basis_document": doc.name})
        else:
            in_warehouses.append({**dims, "bin": row.get("bin") or None})
    if not order_scheme:
        # an order warehouse gets its serial numbers from the order; the document only enters them
        for row, text, number in _serial_rows(doc):
            name = _serial_name(row.get("item"), row.get("item_variant") or None, text)
            if not name:
                continue
            serial_stock.append(
                {
                    "organization": organization,
                    "serial_number": name,
                    "warehouse": warehouse,
                    "bin": row.get("bin") or None,
                    "state": "in_stock",
                    "qty": 1,
                    "direction": "receipt",
                    "line_no": number,
                }
            )
    income = []
    amount = round(flt(doc.get("document_amount")), 2)
    if amount:
        income.append(
            {
                "organization": organization,
                "department": doc.get("department"),
                "business_line": doc.get("business_line"),
                "income_expense_item": doc.get("income_item"),
                "income": amount,
                "direction": "receipt",
            }
        )
    return {STOCK: stock, IN_WAREHOUSES: in_warehouses, TO_RECEIVE: to_receive, SERIAL_STOCK: serial_stock, INCOME: income}


def _check_not_used(movements):
    """Unposting or lowering a posted document: the balance of its keys is not below 0, else the stock is already used."""
    for register, dimensions in (
        (STOCK, ("organization", "warehouse", "item", "item_variant", "batch")),
        (IN_WAREHOUSES, ("organization", "warehouse", "bin", "item", "item_variant", "batch")),
    ):
        keys = {tuple((row.get(d) or None) for d in dimensions) for row in movements.get(register) or []}
        for values in keys:
            where, args = [], []
            for field, value in zip(dimensions, values, strict=True):
                if value:
                    where.append(f"`{field}` = %s")
                    args.append(value)
                else:
                    where.append(f"coalesce(`{field}`, '') = ''")
            if register == STOCK:
                where.append("coalesce(`customer_order`, '') = '' and coalesce(`production_order`, '') = ''")
            result = frappe.db.sql(f"select coalesce(sum(`qty`), 0) from `tab{register}` where {' and '.join(where)}", args)  # noqa: S608
            if flt(result[0][0]) < -EPSILON:
                frappe.throw(USED_MESSAGE, frappe.ValidationError)


@frappe.whitelist()
def make_from_count(source_name):
    """Stock Surplus on the basis of a posted Stock Count (SKL-033, А18); registered in `BASIS` by SKL-025."""
    from beeone_app.inventory.doctype.stock_surplus import stock_surplus_form as form

    form.check_count_basis(source_name)
    count = frappe.db.get_value("Stock Count", source_name, ["organization", "warehouse", "department"], as_dict=True)
    doc = frappe.new_doc(DOCTYPE)
    doc.organization = count.organization
    doc.warehouse = count.warehouse
    doc.department = count.department
    doc.stock_count = source_name
    doc.operation_kind = "surplus"
    doc.income_item = form._surplus_income_item()
    doc.business_line = form._setting("default_business_line")
    doc.posting_date = nowdate()
    doc.posting_time = frappe.utils.nowtime()
    form._fill_by_stock_count(doc, source_name)
    form.calc_stock_surplus_totals(doc)
    return doc
