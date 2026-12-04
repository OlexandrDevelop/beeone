# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Supplier Return: movements of the registers (ZAK-040).

Source of truth: docs/закупівлі/повернення-постачальнику.md («Рухи по регістрах», А10з). Writes «Запаси»,
«Запаси на складах», «Запаси до відвантаження», «Запаси, прийняті на комісію», «Закупівлі»,
«Замовлення постачальникам», «Розрахунки з постачальниками» and «Серійні номери в запасах». The VAT tax-credit
correction is not written by the document (it goes through the correction calculation, П2) and the accounting
entries are made from the document by the accounting subsystem.

`make_movements(doc)` returns {register: [rows]}. An expense is written with a negative quantity (and amount),
a receipt with a positive one, as in the other documents. Rows with a zero quantity are not written. Cancelling
removes the rows and editing a posted document rewrites them: the platform does both from this list.
The control of negative balances is not here (checks of posting). The balance is read without the rows of this very
document, so it is the balance «before the document».
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

DOCTYPE = "Supplier Return"
TABLE = "inventory"
SERIALS = "serial_numbers"
TO_SUPPLIER = "to_supplier"
TO_CONSIGNOR = "to_consignor"

STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
TO_SHIP = "Stock To Ship"
CONSIGNMENT = "Consignment Stock"
PURCHASES = "Purchases Register"
SUPPLIER_ORDERS = "Supplier Orders Register"
SETTLEMENTS = "Supplier Settlements"
SERIAL_STOCK = "Serial Numbers Stock"
MOVEMENT_REGISTERS = [
    STOCK,
    IN_WAREHOUSES,
    TO_SHIP,
    CONSIGNMENT,
    PURCHASES,
    SUPPLIER_ORDERS,
    SETTLEMENTS,
    SERIAL_STOCK,
]
MONEY = Decimal("0.01")
EPSILON = Decimal("0.005")
BY_DOCUMENTS = "by_documents"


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


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


def _kind(doc) -> str:
    return doc.get("operation_kind") or TO_SUPPLIER


def _base_qty(row) -> Decimal:
    return _dec(row.get("qty")) * _dec(row.get("conversion_factor") or 1)


def _rows(doc):
    """[(row number, row, base quantity)] of the stock rows with a non-zero quantity."""
    result = []
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        qty = _base_qty(row)
        if row.get("item") and qty > 0 and frappe.db.get_value("Item", row.item, "item_type") == "stock":
            result.append((no, row, qty))
    return result


def _own_filter(doc, conditions, values, moment=False):
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=DOCTYPE)
    if moment and doc.get("posting_date"):
        # the stock as it was at the moment of the document, not with the later movements (T-2562)
        conditions.append(
            "(`posting_date` < %(moment_date)s OR (`posting_date` = %(moment_date)s AND `posting_time` <= %(moment_time)s))"
        )
        values.update(moment_date=doc.posting_date, moment_time=doc.get("posting_time") or "23:59:59")


def _stock_sums(doc, row):
    """(qty, amount) of the register «Запаси» of the row's item/batch (all orders), without this document."""
    conditions = [
        "`organization` = %(organization)s",
        "`warehouse` = %(warehouse)s",
        "`item` = %(item)s",
    ]
    values = {"organization": doc.get("organization"), "warehouse": doc.get("warehouse"), "item": row.item}
    if row.get("item_variant"):
        conditions.append("`item_variant` = %(variant)s")
        values["variant"] = row.item_variant
    else:
        conditions.append("(`item_variant` IS NULL OR `item_variant` = '')")
    if row.get("batch"):
        conditions.append("`batch` = %(batch)s")
        values["batch"] = row.batch
    _own_filter(doc, conditions, values, moment=True)
    found = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabStock` where {' and '.join(conditions)}",
        values,
    )
    qty, amount = found[0] if found else (0, 0)
    return _dec(qty), _dec(amount)


def _unit_cost(doc, row) -> Decimal:
    """А10з: the cost of a base unit before the document — of the batch layer of the receipt (FIFO) or the
    current average of the item; the difference with the return amount is set by the closing of the month."""
    qty, amount = _stock_sums(doc, row)
    return amount / qty if qty > 0 else Decimal(0)


def _base(doc, no, row=None) -> dict:
    result = {"organization": doc.get("organization"), "line_no": no}
    if row is not None:
        result.update(item=row.item, item_variant=row.get("item_variant") or None, batch=row.get("batch") or None)
    return result


def _order_warehouse(doc) -> bool:
    warehouse = doc.get("warehouse")
    return bool(warehouse) and bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


# ---------------------------------------------------------------- stock


def stock_movements(doc):
    if _kind(doc) != TO_SUPPLIER:
        return []
    rows = []
    for no, row, qty in _rows(doc):
        unit = _unit_cost(doc, row)
        rows.append(
            {
                **_base(doc, no, row),
                "warehouse": doc.get("warehouse"),
                "customer_order": None,
                "qty": -float(qty),
                "amount": -_money(qty * unit),
                "direction": "expense",
            }
        )
    return rows


def in_warehouses_movements(doc):
    """Expense from the bin; both kinds. A warehouse with the order scheme gets the receipt «Запаси до відвантаження»."""
    if _order_warehouse(doc):
        return []
    return [
        {
            **_base(doc, no, row),
            "warehouse": doc.get("warehouse"),
            "bin": row.get("bin") or None,
            "qty": -float(qty),
            "direction": "expense",
        }
        for no, row, qty in _rows(doc)
    ]


def to_ship_movements(doc):
    if not _order_warehouse(doc):
        return []
    return [
        {
            **_base(doc, no, row),
            "warehouse": doc.get("warehouse"),
            "basis_document_type": DOCTYPE,
            "basis_document": doc.name,
            "qty": float(qty),
            "direction": "receipt",
        }
        for no, row, qty in _rows(doc)
    ]


def consignment_movements(doc):
    """Return to a consignor: expense «прийняті від комітента» (on hand)."""
    if _kind(doc) != TO_CONSIGNOR:
        return []
    rows = []
    for no, row, qty in _rows(doc):
        rows.append(
            {
                **_base(doc, no, row),
                "kind": "accepted",
                "state": "on_hand",
                "counterparty": doc.get("counterparty"),
                "contract": doc.get("contract"),
                "qty": -float(qty),
                "amount": -_money(qty * _unit_cost(doc, row)),
                "direction": "expense",
            }
        )
    return rows


# ---------------------------------------------------------------- purchases, orders


def _accounting_factor(doc) -> Decimal:
    rate = _dec(doc.get("exchange_rate")) or Decimal(1)
    multiplicity = _dec(doc.get("exchange_multiplicity")) or Decimal(1)
    return rate / multiplicity


def _net(doc, row) -> Decimal:
    amount = _dec(row.get("amount"))
    return amount - _dec(row.get("vat_amount")) if doc.get("amount_includes_vat") else amount


def purchases_movements(doc):
    """Turnover with negative `qty`, `amount` (without VAT, accounting currency) and `vat_amount`."""
    if _kind(doc) != TO_SUPPLIER:
        return []
    factor = _accounting_factor(doc)
    rows = []
    for no, row, qty in _rows(doc):
        rows.append(
            {
                **_base(doc, no, row),
                "purchase_document_type": DOCTYPE,
                "purchase_document": doc.name,
                "counterparty": doc.get("counterparty"),
                "contract": doc.get("contract"),
                "supplier_order": row.get("row_supplier_order") or None,
                "warehouse": doc.get("warehouse"),
                "department": doc.get("department"),
                "responsible": doc.get("responsible"),
                "currency": doc.get("currency"),
                "qty": -float(qty),
                "amount": -_money(_net(doc, row) * factor),
                "vat_amount": -_money(_dec(row.get("vat_amount")) * factor),
                "amount_currency": -_money(_net(doc, row)),
                "direction": "expense",
            }
        )
    return rows


def supplier_orders_movements(doc):
    """Receipt of the ordered quantity back, with `restore_order_balance` and a row order."""
    if not doc.get("restore_order_balance"):
        return []
    rows = []
    for no, row, qty in _rows(doc):
        order = row.get("row_supplier_order")
        if not order:
            continue
        rows.append(
            {
                "organization": doc.get("organization"),
                "supplier_order": order,
                "item": row.item,
                "item_variant": row.get("item_variant") or None,
                "qty": float(qty),
                "direction": "receipt",
                "line_no": no,
            }
        )
    return rows


# ---------------------------------------------------------------- settlements


def _settlement_currency(doc):
    return frappe.db.get_value("Counterparty Contract", doc.get("contract"), "settlement_currency")


def _currency_rate(currency, date) -> Decimal:
    """`rate / multiplicity` of the currency on the date (the accounting currency is 1)."""
    row = frappe.db.sql(
        "select `rate`, `multiplicity` from `tabCurrency Rate` where `currency` = %s and `rate_date` <= %s "
        "order by `rate_date` desc limit 1",
        (currency, date),
    )
    if not row:
        return Decimal(1)
    return _dec(row[0][0]) / (_dec(row[0][1]) or Decimal(1))


def _debt_balance(doc, key) -> tuple[Decimal, Decimal]:
    """(amount in the settlement currency, amount) of the debt of the contract (of the key document under
    «по документах»), without this document."""
    conditions = [
        "`organization` = %(organization)s",
        "`counterparty` = %(counterparty)s",
        "`contract` = %(contract)s",
        "`settlement_type` = 'debt'",
    ]
    values = {
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
    }
    if key:
        conditions.append("`settlement_document_type` = %(kind)s and `settlement_document` = %(document)s")
        values.update(kind=key[0], document=key[1])
    _own_filter(doc, conditions, values)
    found = frappe.db.sql(
        "select coalesce(sum(`amount_currency`), 0), coalesce(sum(`amount`), 0) from `tabSupplier Settlements` "
        f"where {' and '.join(conditions)}",
        values,
    )
    cur, acc = found[0] if found else (0, 0)
    return _dec(cur), _dec(acc)


def _row(doc, key, direction, settlement_type, cur, acc):
    return {
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
        "settlement_document_type": key[0] if key else None,
        "settlement_document": key[1] if key else None,
        "settlement_type": settlement_type,
        "amount_currency": _money(cur if direction == "receipt" else -cur),
        "amount": _money(acc if direction == "receipt" else -acc),
        "direction": direction,
    }


def settlement_movements(doc):
    """Expense «Борг» for `document_amount` in the settlement currency; the part above the debt becomes
    the receipt «Аванс» (the supplier owes us)."""
    if _kind(doc) != TO_SUPPLIER or not doc.get("contract"):
        return []
    total = _dec(doc.get("document_amount"))
    if total <= 0:
        return []
    acc_total = total * _accounting_factor(doc)
    currency = _settlement_currency(doc)
    if currency and currency != doc.get("currency"):
        cur_total = acc_total / _currency_rate(currency, doc.get("posting_date"))
    else:
        cur_total = total
    mode = frappe.db.get_value("Counterparty Contract", doc.contract, "settlement_mode")
    key = (("Purchase Receipt", doc.base_receipt) if mode == BY_DOCUMENTS and doc.get("base_receipt") else None)
    debt_cur, debt_acc = _debt_balance(doc, key)
    take_cur = min(cur_total, max(debt_cur, Decimal(0)))
    rows = []
    if take_cur > EPSILON:
        take_acc = acc_total * take_cur / cur_total
        rows.append(_row(doc, key, "expense", "debt", take_cur, take_acc))
        acc_left, cur_left = acc_total - take_acc, cur_total - take_cur
    else:
        acc_left, cur_left = acc_total, cur_total
    if cur_left > EPSILON:
        rows.append(_row(doc, (DOCTYPE, doc.name), "receipt", "advance", cur_left, acc_left))
    return rows


# ---------------------------------------------------------------- serial numbers


def serial_movements(doc):
    """Each serial number leaves the stock «На складі». The state «Повернуто постачальнику» of the docs is not
    in the register's enumeration, so only the expense is written."""
    if _kind(doc) != TO_SUPPLIER:
        return []
    inventory = doc.get(TABLE) or []
    rows = []
    for number in doc.get(SERIALS) or []:
        if not number.get("serial_number"):
            continue
        index = int(number.get("inventory_row") or 0)
        bin_ = (inventory[index - 1].get("bin") if 0 < index <= len(inventory) else None) or None
        rows.append(
            {
                "organization": doc.get("organization"),
                "serial_number": number.serial_number,
                "warehouse": doc.get("warehouse"),
                "bin": bin_,
                "state": "in_stock",
                "qty": -1,
                "direction": "expense",
                "line_no": index,
            }
        )
    return rows


_BUILDERS = {
    STOCK: stock_movements,
    IN_WAREHOUSES: in_warehouses_movements,
    TO_SHIP: to_ship_movements,
    CONSIGNMENT: consignment_movements,
    PURCHASES: purchases_movements,
    SUPPLIER_ORDERS: supplier_orders_movements,
    SETTLEMENTS: settlement_movements,
    SERIAL_STOCK: serial_movements,
}


def make_movements(doc) -> dict[str, list[dict]]:
    """{register: rows} of the posted Supplier Return."""
    return {register: builder(doc) for register, builder in _BUILDERS.items()}
