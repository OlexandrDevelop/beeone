# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Purchase Receipt: movements of the registers.

Source of truth: docs/закупівлі/прибуткова-накладна.md («Рухи по регістрах», А7з, А8з, А9з). The kind «Від постачальника»
writes «Запаси» (cost А8з; А9з: the automatic reserve under the customer order), «Запаси на складах» or «Запаси до
отримання» (order scheme), «Закупівлі» (the rows «Запаси» and «Витрати»), «Замовлення постачальникам», «Розрахунки з
постачальниками» (debt of all the tables; the advances of the contract are offset first under «за договором»), «Доходи і
витрати» for the table «Витрати», «Ціни номенклатури контрагентів» (`register_supplier_prices`), «Серійні номери в
запасах» and «ПДВ: перша подія» (received). The table «Майно» writes only the settlements and the VAT event. The kind
«Прийом на комісію» writes «Запаси, прийняті на комісію» and the physical stock. The tax credit is written by the incoming
tax invoice, the accounting entries by the ledger subsystem.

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
SUPPLIER_PRICES = "Counterparty Item Price"
SERIAL_STOCK = "Serial Numbers Stock"
MANAGEMENT_ENTRY = "Management Entry"
MOVEMENT_REGISTERS = [STOCK, IN_WAREHOUSES, TO_RECEIVE, CONSIGNMENT, PURCHASES, SUPPLIER_ORDERS, SETTLEMENTS, INCOME,
    SUPPLIER_PRICES, SERIAL_STOCK, FIRST_EVENT, MANAGEMENT_ENTRY]
MONEY = Decimal("0.01")
EPSILON = Decimal("0.005")
BY_DOCUMENTS = "by_documents"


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
    from beeone_app.hooks import ensure_document_movements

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


def _expense_rows(doc):
    """[(row number, row, quantity)] of the table «Витрати» (the services of the supplier) with a non-zero quantity."""
    return [(no, row, _dec(row.get("qty"))) for no, row in enumerate(doc.get("expenses") or [], start=1)
        if row.get("expense_item") and _dec(row.get("qty")) > 0]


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


def _balance(sql, args) -> Decimal:
    return _dec(frappe.db.sql(sql, args)[0][0])


def _reserve_shortage(doc, order, item, variant) -> Decimal:
    """А9з: the shortage of the reserve of the customer order for the item — the ordered balance of the register «Замовлення
    покупців» less the reserve in the register «Запаси» on the warehouse of the receipt (without this document)."""
    ordered = _balance(
        'SELECT coalesce(sum("qty"), 0) FROM "tabCustomer Orders Register" WHERE "customer_order" = %s AND "item" = %s '
        "AND coalesce(\"item_variant\", '') = %s",
        (order, item, variant or ""),
    )
    reserved = _balance(
        'SELECT coalesce(sum("qty"), 0) FROM "tabStock" WHERE "customer_order" = %s AND "item" = %s AND "warehouse" = %s '
        "AND coalesce(\"item_variant\", '') = %s AND NOT (\"registrar_type\" = %s AND \"registrar\" = %s)",
        (order, item, doc.get("warehouse"), variant or "", DOCTYPE, doc.get("name") or ""),
    )
    return max(ordered - reserved, Decimal(0))


def _reservable(doc, order) -> bool:
    """The order is open, has this warehouse as the warehouse of the reserve and the option «Резервування» is on."""
    from beeone_app.company.settings import is_enabled

    if not order or not is_enabled("use_reservation"):
        return False
    values = frappe.db.get_value("Customer Order", order, ["reserve_warehouse", "order_state"], as_dict=True)
    if not values or values.reserve_warehouse != doc.get("warehouse"):
        return False
    group = frappe.db.get_value("Customer Order State", values.order_state, "state_group") if values.order_state else None
    return group not in ("canceled", "completed")


def reserve_movements(doc):
    """А9з: a row with `row_customer_order` whose order lacks the reserve reserves the receipt at once — an expense of
    the free balance and a receipt into the reserve of the order on `min(qty, shortage)` (the amount stays with the free balance)."""
    rows = []
    taken: dict = {}
    for no, row, qty in _stock_rows(doc):
        order = row.get("row_customer_order")
        if not _reservable(doc, order):
            continue
        key = (order, row.item, row.get("item_variant") or None)
        if key not in taken:
            taken[key] = _reserve_shortage(doc, *key)
        take = min(qty, taken[key])
        if take <= 0:
            continue
        taken[key] -= take
        base = {**_base(doc, no, row), "warehouse": doc.get("warehouse"), "qty": float(take), "amount": 0}
        rows.append({**base, "customer_order": None, "qty": -float(take), "direction": "expense"})
        rows.append({**base, "customer_order": order, "direction": "receipt"})
    return rows


def stock_movements(doc):
    if _kind(doc) != FROM_SUPPLIER:
        return []
    rows = [
        {**_base(doc, no, row), "warehouse": doc.get("warehouse"), "customer_order": None, "qty": float(qty),
            "amount": _money(_cost(doc, row)), "direction": "receipt"}
        for no, row, qty in _stock_rows(doc)
    ]
    return rows + reserve_movements(doc)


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
    """Turnover of the rows «Запаси» and «Витрати»: quantity, amount without VAT, VAT (the table «Майно» is not written)."""
    if _kind(doc) != FROM_SUPPLIER:
        return []
    factor = _factor(doc)
    rows = []
    for no, row, qty in _stock_rows(doc):
        rows.append({
            **_base(doc, no, row), "purchase_document_type": DOCTYPE, "purchase_document": doc.name,
            "counterparty": doc.get("counterparty"), "contract": doc.get("contract"),
            "supplier_order": row.get("row_supplier_order") or doc.get("supplier_order") or None,
            "warehouse": doc.get("warehouse"), "department": doc.get("department"), "responsible": doc.get("responsible"),
            "currency": doc.get("currency"), "qty": float(qty), "amount": _money(_net(doc, row) * factor),
            "vat_amount": _money(_dec(row.get("vat_amount")) * factor), "amount_currency": _money(_net(doc, row)),
            "direction": "receipt",
        })
    for no, row, qty in _expense_rows(doc):
        rows.append({
            "organization": doc.get("organization"), "line_no": len(rows) + 1, "item": row.expense_item,
            "item_variant": None, "batch": None, "purchase_document_type": DOCTYPE, "purchase_document": doc.name,
            "counterparty": doc.get("counterparty"), "contract": doc.get("contract"),
            "supplier_order": doc.get("supplier_order") or None, "warehouse": doc.get("warehouse"),
            "department": doc.get("department"), "responsible": doc.get("responsible"), "currency": doc.get("currency"),
            "qty": float(qty), "amount": _money(_net(doc, row) * factor),
            "vat_amount": _money(_dec(row.get("vat_amount")) * factor), "amount_currency": _money(_net(doc, row)),
            "direction": "receipt",
        })
    return rows


def supplier_orders_movements(doc):
    """Expense of the received quantity by the row order (or the header order)."""
    if _kind(doc) != FROM_SUPPLIER:
        return []
    rows = []
    for no, row, qty in _stock_rows(doc):
        order = row.get("row_supplier_order") or doc.get("supplier_order")
        if not order:
            continue
        rows.append({"organization": doc.get("organization"), "supplier_order": order, "item": row.item,
            "item_variant": row.get("item_variant") or None, "customer_order": row.get("row_customer_order") or None,
            "qty": -float(qty), "direction": "expense", "line_no": no})
    return rows


def income_movements(doc):
    """Expense of the table «Витрати» by the expense item of the row; without the tax credit the VAT is part of the expense."""
    if _kind(doc) != FROM_SUPPLIER:
        return []
    line = frappe.db.get_single_value("BeeOne Settings", "default_business_line")
    if not line:
        return []
    return [
        {"organization": doc.get("organization"), "department": doc.get("department"), "business_line": line,
            "income_expense_item": row.get("income_expense_item"), "expense": _money(_cost(doc, row)),
            "direction": "expense", "line_no": no}
        for no, row, qty in _expense_rows(doc) if row.get("income_expense_item")
    ]


def _unit_name(row):
    """The unit of the register of prices: the classifier unit (a unit of the item is a record of «Item UOM»)."""
    if row.get("uom_doctype") == "Item UOM":
        return frappe.db.get_value("Item UOM", row.uom, "uom")
    return row.get("uom")


def supplier_price_context(doc):
    """(price type, includes VAT, currency factor of the document / factor of the price type) of a receipt that registers
    supplier prices; None when it does not (not «від постачальника», option `register_supplier_prices` off, no type)."""
    price_type = doc.get("counterparty_price_type")
    if _kind(doc) != FROM_SUPPLIER or not doc.get("register_supplier_prices") or not price_type:
        return None
    from beeone_app.sales.doctype.customer_order import pricing as sales_pricing

    type_currency, type_includes_vat = frappe.db.get_value("Counterparty Price Type", price_type, ["currency", "amount_includes_vat"])
    type_factor = Decimal(1)
    if type_currency:
        rate, multiplicity = sales_pricing._currency_rate(type_currency, doc.get("posting_date"))
        type_factor = _dec(rate) / (_dec(multiplicity) or Decimal(1))
    return price_type, bool(type_includes_vat), type_factor


def supplier_price_row(doc, row, context, extra=Decimal(0)):
    """The register row of the price of the unit of a receipt row (without the period), in the currency and the VAT flag
    of the price type; `extra` — an amount per unit of the row already in them (additional costs); None for a price ≤ 0."""
    price_type, type_includes_vat, type_factor = context
    price = _dec(row.get("price"))
    if price <= 0:
        return None
    price = price * _factor(doc) / type_factor
    if doc.get("vat_taxation") == "taxable" and bool(doc.get("amount_includes_vat")) != type_includes_vat:
        vat = 1 + _dec(frappe.db.get_value("VAT Rate", row.get("vat_rate"), "rate")) / 100
        price = price / vat if doc.get("amount_includes_vat") else price * vat
    return {"counterparty_price_type": price_type, "counterparty": doc.get("counterparty"),
        "item": row.item, "item_variant": row.get("item_variant") or None, "price": _money(price + extra),
        "uom": _unit_name(row), "conversion_factor": float(_dec(row.get("conversion_factor") or 1)),
        "supplier_sku": row.get("supplier_sku") or None}


def supplier_prices_movements(doc):
    """«Ціни номенклатури контрагентів»: the price of the unit of a stock row (> 0) in the currency of the price type under
    the option `register_supplier_prices`; the period is the moment of the document, `supplier_sku` is the column of the row."""
    context = supplier_price_context(doc)
    if not context:
        return []
    from frappe.utils import get_datetime

    date = str(doc.get("posting_date"))[:10]
    at = get_datetime(f"{date} {doc.get('posting_time') or '00:00:00'}")
    rows = []
    for _no, row, _qty in _stock_rows(doc):
        found = supplier_price_row(doc, row, context)
        if found:
            rows.append({"period": at, **found})
    return rows


def serial_movements(doc):
    """Receipt of the typed serial numbers into the register «Серійні номери в запасах» (state «На складі»); a warehouse of
    the order scheme gets them from the order."""
    if _kind(doc) != FROM_SUPPLIER and _kind(doc) != COMMISSION:
        return []
    if _order_warehouse(doc):
        return []
    from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_references import serial_name, serial_rows

    rows = []
    for row, text, serial in serial_rows(doc):
        name = serial_name(row.get("item"), row.get("item_variant") or None, text)
        if not name:
            continue
        rows.append({"organization": doc.get("organization"), "serial_number": name, "warehouse": doc.get("warehouse"),
            "bin": row.get("bin") or None, "state": "in_stock", "qty": 1, "direction": "receipt",
            "line_no": int(serial.get("inventory_row") or 0)})
    return rows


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
    total = _dec(doc.get("document_amount")) or sum(
        (_dec(r.get("total")) for table in (TABLE, "expenses", "assets") for r in doc.get(table) or []), Decimal(0))
    if total <= 0:
        return []
    contract = frappe.db.get_value("Counterparty Contract", doc.contract, ["settlement_currency", "settlement_mode"],
        as_dict=True)
    acc_total = total * _factor(doc)
    cur_total = total
    if contract and contract.settlement_currency and contract.settlement_currency != doc.get("currency"):
        from beeone_app.sales.doctype.customer_order import pricing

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
    from beeone_app.company.policy import is_vat_payer
    from beeone_app.company.settings import is_enabled

    if _kind(doc) != FROM_SUPPLIER or not is_enabled("use_vat_accounting") or doc.get("vat_taxation") != "taxable":
        return []
    if not is_vat_payer(doc.get("organization"), doc.get("posting_date")):
        return []
    if not frappe.db.get_value("Counterparty", doc.get("counterparty"), "itn"):
        return []
    factor = _factor(doc)
    per_rate: dict = {}
    for row in [*(doc.get(TABLE) or []), *(doc.get("expenses") or []), *(doc.get("assets") or [])]:
        vat = _dec(row.get("vat_amount"))
        if vat == 0:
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


def management_movements(doc):
    """Management entries for Purchase Receipt (docs/фінанси/регістр-управлінський.md:204):
    УП-ПН-1 Дт 20.1 Кт 31.1 (inventory net amount)
    УП-ПН-2 Дт 34 Кт 31.1 (VAT amount)
    """
    if _kind(doc) != FROM_SUPPLIER:
        return []
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

    chart = _chart()
    factor = _factor(doc)
    contract = doc.get("contract")
    counterparty = doc.get("counterparty")
    contract_mode = frappe.db.get_value("Counterparty Contract", contract, "settlement_mode") if contract else None
    by_doc = (contract_mode == BY_DOCUMENTS)
    doc_pair = (DOCTYPE, doc.name) if by_doc else None
    supplier_values = (counterparty, contract, doc_pair)

    entries = []
    for row in doc.get(TABLE) or []:
        qty = _base_qty(row)
        net_amount = _money(_net(doc, row) * factor)
        if net_amount or qty:
            stock_values = (doc.get("warehouse"), row.get("item"), row.get("batch"))
            entry = _entry(
                doc, chart, "20.1", "31.1", net_amount,
                "УП-ПН-1 Надходження запасів",
                stock_values, supplier_values,
                quantity_debit=float(qty),
            )
            entries.append(entry)

    vat_total = sum((_dec(r.get("vat_amount")) for r in (doc.get(TABLE) or [])), Decimal(0))
    vat_amount = _money(vat_total * factor)
    if vat_amount:
        entry = _entry(
            doc, chart, "34", "31.1", vat_amount,
            "УП-ПН-2 ПДВ за надходженням",
            credit_values=supplier_values,
        )
        entries.append(entry)

    return entries


_BUILDERS = {
    STOCK: stock_movements,
    IN_WAREHOUSES: in_warehouses_movements,
    TO_RECEIVE: to_receive_movements,
    CONSIGNMENT: consignment_movements,
    PURCHASES: purchases_movements,
    SUPPLIER_ORDERS: supplier_orders_movements,
    SETTLEMENTS: settlement_movements,
    INCOME: income_movements,
    SUPPLIER_PRICES: supplier_prices_movements,
    SERIAL_STOCK: serial_movements,
    FIRST_EVENT: first_event_movements,
    MANAGEMENT_ENTRY: management_movements,
}


def make_movements(doc) -> dict[str, list[dict]]:
    """{register: rows} of the posted Purchase Receipt."""
    return {register: builder(doc) for register, builder in _BUILDERS.items()}
