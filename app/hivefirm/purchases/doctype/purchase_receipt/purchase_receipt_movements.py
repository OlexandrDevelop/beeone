# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Purchase Receipt: movements of the registers.

Source of truth: docs/закупівлі/прибуткова-накладна.md («Рухи по регістрах», А7з, А8з). The kind «Від постачальника»
writes «Запаси» (cost А8з), «Запаси на складах» or «Запаси до отримання» (order scheme), «Закупівлі», «Замовлення
постачальникам», «Розрахунки з постачальниками» (debt; the advances of the contract are offset first under «за
договором»), «Доходи і витрати» for the service rows (the document has no separate «Витрати» table: a row with an
item of type «Послуга»/«Робота» is an expense) and «ПДВ: перша подія» (received). The kind «Прийом на комісію» writes
«Запаси, прийняті на комісію» and the physical stock. The tax credit is written by the incoming tax invoice, the
accounting entries by the ledger subsystem. Serial numbers of the receipt are not written yet (no serial tracking in
the documents using this module so far).

`make_movements(doc)` returns {register: [rows]}: a receipt has a positive quantity/amount, an expense a negative one.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

DOCTYPE = "Purchase Receipt"
TABLE = "inventory"
FROM_SUPPLIER = "from_supplier"
COMMISSION = "commission_receipt"

STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
TO_RECEIVE = "Stock To Receive"
CONSIGNMENT = "Consignment Stock"
PURCHASES = "Purchases Register"
SUPPLIER_ORDERS = "Supplier Orders Register"
SETTLEMENTS = "Supplier Settlements"
INCOME = "Income Expense"
FIRST_EVENT = "VAT First Event"
MOVEMENT_REGISTERS = [STOCK, IN_WAREHOUSES, TO_RECEIVE, CONSIGNMENT, PURCHASES, SUPPLIER_ORDERS, SETTLEMENTS, INCOME,
    FIRST_EVENT]
MONEY = Decimal("0.01")
EPSILON = Decimal("0.005")
BY_DOCUMENTS = "by_documents"
SERVICE_TYPES = ("service", "work", "operation")
EXPENSE_ITEM = "other_expenses"


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    present = [name for name in MOVEMENT_REGISTERS if frappe.db.exists("Register", name)]
    wanted = current + [name for name in present if name not in current]
    if current == wanted:
        return
    from hivefirm.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


def _kind(doc) -> str:
    return doc.get("operation_kind") or FROM_SUPPLIER


def _factor(doc) -> Decimal:
    """Document currency → accounting currency."""
    return (_dec(doc.get("exchange_rate")) or Decimal(1)) / (_dec(doc.get("exchange_multiplicity")) or Decimal(1))


def _base_qty(row) -> Decimal:
    return _dec(row.get("qty")) * _dec(row.get("conversion_factor") or 1)


def _item_type(item):
    return frappe.db.get_value("Item", item, "item_type")


def _rows(doc, types):
    """[(row number, row, base quantity)] of the rows whose item type is in `types` with a non-zero quantity."""
    result = []
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        qty = _base_qty(row)
        if row.get("item") and qty > 0 and _item_type(row.item) in types:
            result.append((no, row, qty))
    return result


def _stock_rows(doc):
    return _rows(doc, ("stock",))


def _service_rows(doc):
    return _rows(doc, SERVICE_TYPES)


def _net(doc, row) -> Decimal:
    """Amount of the row without VAT, document currency."""
    amount = _dec(row.get("amount"))
    return amount - _dec(row.get("vat_amount")) if doc.get("amount_includes_vat") else amount


def _cost(doc, row) -> Decimal:
    """А8з: the cost of the received stock in the accounting currency — without VAT; a document without the tax credit
    (not taxable) puts the VAT into the cost."""
    net = _net(doc, row)
    if doc.get("vat_taxation") != "taxable":
        net += _dec(row.get("vat_amount"))
    return net * _factor(doc)


def _order_warehouse(doc) -> bool:
    warehouse = doc.get("warehouse")
    return bool(warehouse) and bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


def _base(doc, no, row):
    return {"organization": doc.get("organization"), "line_no": no, "item": row.item,
        "item_variant": row.get("item_variant") or None, "batch": row.get("batch") or None}


# ---------------------------------------------------------------- stock


def stock_movements(doc):
    if _kind(doc) != FROM_SUPPLIER:
        return []
    return [
        {**_base(doc, no, row), "warehouse": doc.get("warehouse"), "customer_order": None, "qty": float(qty),
            "amount": _money(_cost(doc, row)), "direction": "receipt"}
        for no, row, qty in _stock_rows(doc)
    ]


def in_warehouses_movements(doc):
    if _order_warehouse(doc):
        return []
    return [
        {**_base(doc, no, row), "warehouse": doc.get("warehouse"), "bin": row.get("bin") or None, "qty": float(qty),
            "direction": "receipt"}
        for no, row, qty in _stock_rows(doc)
    ]


def to_receive_movements(doc):
    if not _order_warehouse(doc):
        return []
    return [
        {**_base(doc, no, row), "warehouse": doc.get("warehouse"), "basis_document_type": DOCTYPE,
            "basis_document": doc.name, "qty": float(qty), "direction": "receipt"}
        for no, row, qty in _stock_rows(doc)
    ]


def consignment_movements(doc):
    """Receipt «прийняті від комітента»; the amount is the consignor's transfer value."""
    if _kind(doc) != COMMISSION:
        return []
    return [
        {**_base(doc, no, row), "kind": "accepted", "state": "on_hand", "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"), "qty": float(qty), "amount": _money(_dec(row.get("amount")) * _factor(doc)),
            "direction": "receipt"}
        for no, row, qty in _stock_rows(doc)
    ]


# ---------------------------------------------------------------- purchases, orders, expenses


def purchases_movements(doc):
    """Turnover of the stock and service rows: quantity, amount without VAT, VAT."""
    if _kind(doc) != FROM_SUPPLIER:
        return []
    factor = _factor(doc)
    rows = []
    for no, row, qty in _stock_rows(doc) + _service_rows(doc):
        rows.append({
            **_base(doc, no, row), "purchase_document_type": DOCTYPE, "purchase_document": doc.name,
            "counterparty": doc.get("counterparty"), "contract": doc.get("contract"),
            "supplier_order": row.get("row_supplier_order") or doc.get("supplier_order") or None,
            "warehouse": doc.get("warehouse"), "department": doc.get("department"), "responsible": doc.get("responsible"),
            "currency": doc.get("currency"), "qty": float(qty), "amount": _money(_net(doc, row) * factor),
            "vat_amount": _money(_dec(row.get("vat_amount")) * factor), "amount_currency": _money(_net(doc, row)),
            "direction": "receipt",
        })
    return rows


def supplier_orders_movements(doc):
    """Expense of the ordered quantity by the row order (or the header order)."""
    if _kind(doc) != FROM_SUPPLIER:
        return []
    rows = []
    for no, row, qty in _stock_rows(doc) + _service_rows(doc):
        order = row.get("row_supplier_order") or doc.get("supplier_order")
        if not order:
            continue
        rows.append({"organization": doc.get("organization"), "supplier_order": order, "item": row.item,
            "item_variant": row.get("item_variant") or None, "customer_order": row.get("row_customer_order") or None,
            "qty": -float(qty), "direction": "expense", "line_no": no})
    return rows


def income_movements(doc):
    """Expense of the service rows (the item «Інші витрати»); without the tax credit the VAT is part of the expense."""
    if _kind(doc) != FROM_SUPPLIER:
        return []
    item = frappe.db.get_value("Income Expense Item", {"predefined_id": EXPENSE_ITEM}, "name")
    line = frappe.db.get_single_value("HiveFirm Settings", "default_business_line")
    if not item or not line:
        return []
    return [
        {"organization": doc.get("organization"), "department": doc.get("department"), "business_line": line,
            "income_expense_item": item, "expense": _money(_cost(doc, row)), "direction": "expense", "line_no": no}
        for no, row, qty in _service_rows(doc)
    ]


# ---------------------------------------------------------------- settlements


def _advances(doc):
    """Advances paid to the supplier under the contract with a positive balance, the oldest first; without this document."""
    values = {"organization": doc.get("organization"), "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"), "own": doc.name or "", "own_type": DOCTYPE}
    rows = frappe.db.sql(
        "select `settlement_document_type`, `settlement_document`, `supplier_order`, sum(`amount_currency`), sum(`amount`) "
        "from `tabSupplier Settlements` where `organization` = %(organization)s and `counterparty` = %(counterparty)s "
        "and `contract` = %(contract)s and `settlement_type` = 'advance' "
        "and (`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s) "
        "group by `settlement_document_type`, `settlement_document`, `supplier_order` having sum(`amount_currency`) > 0 "
        "order by min(`posting_date`), min(`creation`)",
        values,
    )
    return [(k or None, d or None, o or None, _dec(cur), _dec(acc)) for k, d, o, cur, acc in rows]


def _settlement_row(doc, key, direction, settlement_type, cur, acc):
    return {"organization": doc.get("organization"), "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"), "settlement_document_type": key[0], "settlement_document": key[1],
        "supplier_order": key[2], "settlement_type": settlement_type,
        "amount_currency": _money(cur if direction == "receipt" else -cur),
        "amount": _money(acc if direction == "receipt" else -acc), "direction": direction}


def settlement_movements(doc):
    """Receipt «Борг» for `document_amount` (А7з); under «за договором» the advances of the contract are offset first."""
    if _kind(doc) != FROM_SUPPLIER or not doc.get("contract"):
        return []
    total = _dec(doc.get("document_amount")) or sum((_dec(r.get("total")) for r in doc.get(TABLE) or []), Decimal(0))
    if total <= 0:
        return []
    contract = frappe.db.get_value("Counterparty Contract", doc.contract, ["settlement_currency", "settlement_mode"],
        as_dict=True)
    acc_total = total * _factor(doc)
    cur_total = total
    if contract and contract.settlement_currency and contract.settlement_currency != doc.get("currency"):
        from hivefirm.sales.doctype.customer_order import pricing

        rate, multiplicity = pricing._currency_rate(contract.settlement_currency, doc.get("posting_date"))
        cur_total = acc_total / (_dec(rate) / (_dec(multiplicity) or Decimal(1)))
    by_documents = bool(contract) and contract.settlement_mode == BY_DOCUMENTS
    key = (DOCTYPE, doc.name, doc.get("supplier_order") or None) if by_documents else (None, None, None)
    rows = []
    left_cur, left_acc = cur_total, acc_total
    if not by_documents:
        for kind, document, order, adv_cur, adv_acc in _advances(doc):
            if left_cur <= EPSILON:
                break
            take = min(adv_cur, left_cur)
            take_acc = adv_acc if take == adv_cur else adv_acc * take / adv_cur
            rows.append(_settlement_row(doc, (kind, document, order), "expense", "advance", take, take_acc))
            left_acc -= acc_total * take / cur_total
            left_cur -= take
        if left_cur <= EPSILON:
            return rows
    rows.append(_settlement_row(doc, key, "receipt", "debt", left_cur, left_acc))
    return rows


# ---------------------------------------------------------------- VAT


def first_event_movements(doc):
    """Receipt «received» per VAT rate when VAT accounting is on, the document is taxable, the organization is a VAT
    payer and the supplier has a tax number."""
    from hivefirm.company.policy import is_vat_payer
    from hivefirm.company.settings import is_enabled

    if _kind(doc) != FROM_SUPPLIER or not is_enabled("use_vat_accounting") or doc.get("vat_taxation") != "taxable":
        return []
    if not is_vat_payer(doc.get("organization"), doc.get("posting_date")):
        return []
    if not frappe.db.get_value("Counterparty", doc.get("counterparty"), "itn"):
        return []
    factor = _factor(doc)
    per_rate: dict = {}
    for row in doc.get(TABLE) or []:
        vat = _dec(row.get("vat_amount"))
        if not row.get("item") or vat == 0:
            continue
        entry = per_rate.setdefault(row.get("vat_rate"), [Decimal(0), Decimal(0)])
        entry[0] += _net(doc, row)
        entry[1] += vat
    return [
        {"organization": doc.get("organization"), "direction": "received", "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"), "event_document_type": DOCTYPE, "event_document": doc.name, "vat_rate": rate,
            "event_kind": "goods_shipment", "base": _money(base * factor), "vat_amount": _money(vat * factor),
            "event_date": doc.get("posting_date"), "movement": "receipt"}
        for rate, (base, vat) in per_rate.items()
    ]


_BUILDERS = {
    STOCK: stock_movements,
    IN_WAREHOUSES: in_warehouses_movements,
    TO_RECEIVE: to_receive_movements,
    CONSIGNMENT: consignment_movements,
    PURCHASES: purchases_movements,
    SUPPLIER_ORDERS: supplier_orders_movements,
    SETTLEMENTS: settlement_movements,
    INCOME: income_movements,
    FIRST_EVENT: first_event_movements,
}


def make_movements(doc) -> dict[str, list[dict]]:
    """{register: rows} of the posted Purchase Receipt."""
    return {register: builder(doc) for register, builder in _BUILDERS.items()}
