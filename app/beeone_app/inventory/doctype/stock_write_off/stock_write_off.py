# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Stock Write-off document, «Списання запасів» (SKL-036): structure, numbering, rights.

Header and row behavior (SKL-037, SKL-038), the checks on save and posting (SKL-039); the movements are SKL-040.
Source: docs/склад/списання-запасів.md («Перевірки при записі і проведенні», «Рухи по регістрах», «Підсумки документа»).
"""

import frappe
from frappe.utils import flt

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "СП"
PERIOD_MESSAGE = "Дата документа в закритому періоді"
DOCTYPE = "Stock Write-off"
TABLE = "inventory"
SERIALS = "serial_numbers"
STOCK_ITEM_TYPES = ("stock",)
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
TO_SHIP = "Stock To Ship"
SERIAL_STOCK = "Serial Numbers Stock"
INCOME = "Income Expense"
MOVEMENT_REGISTERS = [STOCK, IN_WAREHOUSES, TO_SHIP, SERIAL_STOCK, INCOME]


class StockWriteOff(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from beeone_app.inventory.doctype.stock_write_off import stock_write_off_form as form

        form.check_header(self)
        form.check_rows(self)

    def before_submit(self):
        from beeone_app.inventory.doctype.stock_write_off import stock_write_off_form as form

        form.check_on_post(self)
        ensure_movement_registers()

    def before_update_after_submit(self):
        # editing a posted document in place (П17): the movements are rewritten by the platform
        _check_period(self)

    def before_cancel(self):
        _check_period(self)

    def make_movements(self):
        from beeone_app.finance.management_documents import with_management

        return with_management(self, collect_movements(self))

    def check_balances(self):
        """SKL-012/013/014/016 controls over the movements: the free balance, the bin and the serial numbers."""
        from beeone_app.inventory import balances

        movements = self._collect_movements()
        if self.docstatus != 2:
            balances.check_stock(self, movements)
            balances.check_bin_stock(self, movements)
            balances.check_to_ship(self, movements)
            balances.check_serials(self, movements)

    def _post_movements(self):
        super()._post_movements()
        # the cost is read back from the written movements: costing again would see the balance already reduced
        posted = frappe.db.sql(
            "select coalesce(sum(`amount`), 0) from `tabStock` where `registrar_type` = %s and `registrar` = %s and `qty` < 0",
            (DOCTYPE, self.name),
        )
        self._set_total_cost(round(-flt(posted[0][0]), 2))

    def _unpost_movements(self):
        super()._unpost_movements()
        # 0, not NULL: the column is NOT NULL on PostgreSQL; a repost writes the new cost right after
        self._set_total_cost(0)

    def _set_total_cost(self, value):
        """`total_cost` is calculated from the movements of «Запаси»; written directly, it is not edited by the user."""
        self.total_cost = value
        if self.name and not self.is_new():
            self.db_set("total_cost", value, update_modified=False)


# ---------------------------------------------------------------- movements (SKL-040)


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
    from frappe.beeone.registers import posting

    if posting.period_locked(doc):
        frappe.throw(PERIOD_MESSAGE)


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _base_qty(row):
    return round(flt(row.get("qty")) * (flt(row.get("conversion_factor")) or 1.0), 6)


def _moment(doc):
    return f"{str(doc.get('posting_date') or frappe.utils.today())[:10]} {doc.get('posting_time') or '00:00:00'}"


def _order_warehouse(doc):
    warehouse = doc.get("warehouse")
    return bool(warehouse) and bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


def _stock_rows(doc):
    """[(row number, row, base quantity)] of the rows of a stock item with a non-zero quantity."""
    result = []
    for no, row in enumerate(_rows(doc), 1):
        qty = _base_qty(row)
        if not row.get("item") or not qty:
            continue
        if frappe.db.get_value("Item", row.item, "item_type") in STOCK_ITEM_TYPES:
            result.append((no, row, qty))
    return result


def _cost_of(movements):
    """Cost of the write-off: the expense amounts of the movements of «Запаси» (positive)."""
    return round(-sum(flt(r.get("amount")) for r in movements.get(STOCK) or [] if r.get("direction") == "expense"), 2)


def collect_movements(doc):
    """Expense of the free stock of `warehouse` at the cost of А15 (base units) and the rest of the registers.

    The cost is taken once per position: rows of one key are costed cumulatively, so that the sum of the rows is the
    cost of their total quantity. «Запаси на складах» is written for a warehouse without orders (expense from the bin),
    «Запаси до відвантаження» for an order warehouse (receipt: the issue order closes it).
    """
    from beeone_app.inventory.costing import issue_cost

    organization, warehouse = doc.get("organization"), doc.get("warehouse")
    order_scheme = _order_warehouse(doc)
    moment = _moment(doc)
    stock, in_warehouses, to_ship = [], [], []
    taken: dict = {}
    for no, row, qty in _stock_rows(doc):
        variant, batch = row.get("item_variant") or None, row.get("batch") or None
        key = (row.item, variant, batch)
        before = taken.get(key, 0.0)
        taken[key] = before + qty

        def cost(total, row=row, variant=variant, batch=batch):
            return issue_cost(organization, warehouse, row.item, total, moment, variant or "", batch or "") if total else 0.0

        amount = round(cost(taken[key]) - cost(before), 2)
        dims = {
            "organization": organization,
            "warehouse": warehouse,
            "item": row.item,
            "item_variant": variant,
            "batch": batch,
            "line_no": no,
        }
        stock.append(
            {**dims, "qty": -qty, "direction": "expense", "customer_order": None, "production_order": None, "amount": -amount}
        )
        if order_scheme:
            to_ship.append({**dims, "qty": qty, "direction": "receipt", "basis_document_type": DOCTYPE, "basis_document": doc.name})
        else:
            in_warehouses.append({**dims, "qty": -qty, "direction": "expense", "bin": row.get("bin") or None})
    movements = {STOCK: stock, IN_WAREHOUSES: in_warehouses, TO_SHIP: to_ship}
    movements[SERIAL_STOCK] = _serial_movements(doc, order_scheme)
    movements[INCOME] = _income_movements(doc, _cost_of(movements))
    return movements


def _serial_movements(doc, order_scheme):
    """Serial numbers: expense «На складі» and receipt «Списано» (without warehouse).

    An order warehouse gets the physical expense from the issue order, so only «Списано» is written for it.
    """
    rows = {row.idx: row for row in _rows(doc)}
    result = []
    for serial in doc.get(SERIALS) or []:
        row = rows.get(serial.get("inventory_row"))
        if row is None or not serial.get("serial_number"):
            continue
        dims = {"organization": doc.get("organization"), "serial_number": serial.serial_number, "line_no": row.idx}
        if not order_scheme:
            result.append(
                {**dims, "warehouse": doc.get("warehouse"), "bin": row.get("bin") or None, "state": "in_stock", "qty": -1, "direction": "expense"}
            )
        result.append({**dims, "warehouse": None, "bin": None, "state": "written_off", "qty": 1, "direction": "receipt"})
    return result


def _income_movements(doc, cost):
    """Expense turnover: the cost of the write-off by the organization, department, business line and expense item."""
    if not cost:
        return []
    return [
        {
            "organization": doc.get("organization"),
            "department": doc.get("department"),
            "business_line": doc.get("business_line"),
            "income_expense_item": doc.get("expense_item"),
            "expense": cost,
            "direction": "expense",
        }
    ]


@frappe.whitelist()
def make_from_count(source_name):
    """Stock Write-off on the basis of a posted Stock Count (SKL-041, А16); registered in `BASIS` by SKL-025."""
    from beeone_app.inventory.doctype.stock_write_off import stock_write_off_form as form

    form.check_count_basis(source_name)
    count = frappe.db.get_value("Stock Count", source_name, ["organization", "warehouse", "department"], as_dict=True)
    doc = frappe.new_doc("Stock Write-off")
    doc.organization = count.organization
    doc.warehouse = count.warehouse
    doc.department = count.department
    doc.stock_count = source_name
    doc.operation_kind = "shortage"
    doc.expense_item = form._default_expense_item("shortage")
    doc.business_line = form._main_business_line()
    doc.culprit = None
    doc.compensation_amount = None
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    form._fill_by_stock_count(doc, source_name)
    return doc


# Frappe looks the controller up as the DocType name without spaces and hyphens: «Stock Write-off» -> StockWriteoff
StockWriteoff = StockWriteOff
