# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Return: movements of the registers (PRD-114).

Source of truth: docs/продажі/повернення-від-покупця.md («Алгоритми» А10; «Рухи по регістрах»; «Скасування проведення і
повторне проведення»). Written: «Запаси», «Запаси на складах» / «Запаси до отримання», «Запаси, передані на комісію»,
«Продажі», «Замовлення покупців», «Розрахунки з покупцями», «Доходи і витрати», «Серійні номери в запасах»,
«ПДВ: перша подія» and the book of income and expenses (a sole proprietor on the general system).

The quantity is in base units (`qty × conversion_factor`), money in the accounting currency
(`× exchange_rate / exchange_multiplicity`). A receipt is written with a positive quantity, an expense with a negative
one; the storno of a turnover is a receipt with negative figures, as in the Sales Shipment. Cancelling and editing a
posted document are done by the platform from the lists returned here. The accounting entries and the VAT liability
are not written here (the posting engine and the correction calculation).

А10: the cost of a returned unit is the cost at which it was shipped (the «Запаси» rows of the base shipment); without
a base it is the current average of the item on the warehouse (the closing of the month corrects it).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_return.customer_return_registry import movements

DOCTYPE = "Customer Return"
BASE_DOCTYPE = "Sales Shipment"
TABLE = "inventory"
SERIALS = "serial_numbers"
FROM_CUSTOMER = "from_customer"
FROM_COMMISSION_AGENT = "from_commission_agent"
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
TO_RECEIVE = "Stock To Receive"
COMMISSION = "Consignment Stock"
SALES = "Sales Register"
ORDERS = "Customer Orders Register"
SETTLEMENTS = "Customer Settlements"
INCOME = "Income Expense"
SERIAL_STOCK = "Serial Numbers Stock"
FIRST_EVENT = "VAT First Event"
BOOK = "Tax Book Entry"
MOVEMENT_REGISTERS = [
    STOCK,
    IN_WAREHOUSES,
    TO_RECEIVE,
    COMMISSION,
    SALES,
    ORDERS,
    SETTLEMENTS,
    INCOME,
    SERIAL_STOCK,
    FIRST_EVENT,
    BOOK,
]
BY_DOCUMENTS = "by_documents"
REVENUE_ITEM = "sales_revenue"
COST_ITEM = "cost_of_goods"
MONEY = Decimal("0.01")
EPSILON = Decimal("0.005")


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


# ---------------------------------------------------------------- helpers


def _money(value) -> float:
    return float(Decimal(str(value)).quantize(MONEY, rounding=ROUND_HALF_UP))


def _factor(doc) -> Decimal:
    """Rate of the document to the accounting currency: `exchange_rate / exchange_multiplicity`."""
    return pricing._dec(doc.get("exchange_rate") or 1) / pricing._dec(doc.get("exchange_multiplicity") or 1)


def _base_qty(row) -> Decimal:
    return pricing._dec(row.get("qty")) * pricing._dec(row.get("conversion_factor") or 1)


def _amount_without_vat(doc, row) -> Decimal:
    """`amount`; with «ціна включає ПДВ» the VAT is inside it: `amount − vat_amount`."""
    amount = pricing._dec(row.get("amount"))
    if doc.get("amount_includes_vat"):
        amount -= pricing._dec(row.get("vat_amount"))
    return amount


def _from_customer(doc) -> bool:
    return (doc.get("operation_kind") or FROM_CUSTOMER) == FROM_CUSTOMER


def _from_commission(doc) -> bool:
    return doc.get("operation_kind") == FROM_COMMISSION_AGENT


def _rows(doc):
    """[(row number, row)] of the rows of «Запаси» with an item."""
    return [(no, row) for no, row in enumerate(doc.get(TABLE) or [], start=1) if row.get("item")]


def _stock_rows(doc):
    """[(row number, row)] of the rows with a stock item and a non-zero quantity."""
    return [
        (no, row)
        for no, row in _rows(doc)
        if _base_qty(row) != 0 and frappe.db.get_value("Item", row.item, "item_type") == "stock"
    ]


def _order_warehouse(doc) -> bool:
    warehouse = doc.get("warehouse")
    return bool(warehouse) and bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


def _dimension(conditions, values, key, value):
    if value in (None, ""):
        conditions.append(f"(`{key}` IS NULL OR `{key}` = '')")
    else:
        conditions.append(f"`{key}` = %({key})s")
        values[key] = value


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


# ---------------------------------------------------------------- А10: the cost of a returned unit


def _shipped_unit_cost(doc, row):
    """Cost of a base unit at which the base shipment wrote the stock off; None when it is not found."""
    base = doc.get("base_shipment")
    if not base:
        return None
    conditions = ["`registrar_type` = %(base_type)s", "`registrar` = %(base)s", "`item` = %(item)s", "`qty` < 0"]
    values = {"base_type": BASE_DOCTYPE, "base": base, "item": row.item}
    _dimension(conditions, values, "item_variant", row.get("item_variant") or None)
    if row.get("batch"):
        _dimension(conditions, values, "batch", row.batch)
    found = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabStock` where {' and '.join(conditions)}",
        values,
    )
    qty, amount = (Decimal(str(value or 0)) for value in found[0]) if found else (Decimal(0), Decimal(0))
    return amount / qty if qty < 0 else None


def _consigned_unit_cost(doc, row):
    """Cost of a base unit of the stock transferred to the commission agent (amount / quantity of its balance)."""
    conditions = [
        "`organization` = %(organization)s",
        "`kind` = 'transferred'",
        "`state` = 'on_hand'",
        "`item` = %(item)s",
    ]
    values = {"organization": doc.get("organization"), "item": row.item}
    _dimension(conditions, values, "contract", doc.get("contract"))
    _dimension(conditions, values, "item_variant", row.get("item_variant") or None)
    if row.get("batch"):
        _dimension(conditions, values, "batch", row.batch)
    _own_filter(doc, conditions, values, moment=True)
    found = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabConsignment Stock` "
        f"where {' and '.join(conditions)}",
        values,
    )
    qty, amount = (Decimal(str(value or 0)) for value in found[0]) if found else (Decimal(0), Decimal(0))
    return amount / qty if qty > 0 else None


def _average_unit_cost(doc, row):
    """Current average cost of the item on the warehouse (the balance without the rows of this document)."""
    conditions = ["`organization` = %(organization)s", "`warehouse` = %(warehouse)s", "`item` = %(item)s"]
    values = {"organization": doc.get("organization"), "warehouse": doc.get("warehouse"), "item": row.item}
    _dimension(conditions, values, "item_variant", row.get("item_variant") or None)
    if row.get("batch"):
        _dimension(conditions, values, "batch", row.batch)
    _own_filter(doc, conditions, values, moment=True)
    found = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabStock` where {' and '.join(conditions)}",
        values,
    )
    qty, amount = (Decimal(str(value or 0)) for value in found[0]) if found else (Decimal(0), Decimal(0))
    return amount / qty if qty > 0 else Decimal(0)


def unit_cost(doc, row) -> Decimal:
    """А10: the shipping cost of the base; a commission return — the transfer cost; else the average."""
    cost = _shipped_unit_cost(doc, row)
    if cost is None and _from_commission(doc):
        cost = _consigned_unit_cost(doc, row)
    return cost if cost is not None else _average_unit_cost(doc, row)


def row_cost(doc, row) -> Decimal:
    return _base_qty(row) * unit_cost(doc, row)


# ---------------------------------------------------------------- stock registers


@movements(STOCK)
def stock_movements(doc):
    """Receipt of the stock rows (both kinds) on `warehouse` with the cost by А10."""
    rows = []
    for no, row in _stock_rows(doc):
        rows.append(
            {
                "organization": doc.get("organization"),
                "warehouse": doc.get("warehouse"),
                "item": row.item,
                "item_variant": row.get("item_variant") or None,
                "batch": row.get("batch") or None,
                "customer_order": None,
                "qty": float(_base_qty(row)),
                "amount": _money(row_cost(doc, row)),
                "direction": "receipt",
                "line_no": no,
            }
        )
    return rows


@movements(IN_WAREHOUSES)
def in_warehouses_movements(doc):
    """Receipt into the bin of a warehouse that does not use the order scheme."""
    if _order_warehouse(doc):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse"),
            "bin": row.get("bin") or None,
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "qty": float(_base_qty(row)),
            "direction": "receipt",
            "line_no": no,
        }
        for no, row in _stock_rows(doc)
    ]


@movements(TO_RECEIVE)
def to_receive_movements(doc):
    """Receipt «до отримання» of an order warehouse; the incoming order closes it."""
    if not _order_warehouse(doc):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse"),
            "basis_document_type": DOCTYPE,
            "basis_document": doc.name,
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "qty": float(_base_qty(row)),
            "direction": "receipt",
            "line_no": no,
        }
        for no, row in _stock_rows(doc)
    ]


@movements(COMMISSION)
def commission_movements(doc):
    """A return from a commission agent: expense «передані комісіонеру, у наявності» (the agent is `counterparty`)."""
    if not _from_commission(doc):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "kind": "transferred",
            "state": "on_hand",
            "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"),
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "qty": -float(_base_qty(row)),
            "amount": -_money(row_cost(doc, row)),
            "direction": "expense",
            "line_no": no,
        }
        for no, row in _stock_rows(doc)
    ]


@movements(SERIAL_STOCK)
def serial_movements(doc):
    """Each serial number: expense «Відвантажено» and receipt «На складі» (warehouse, bin of the row)."""
    rows = []
    inventory = doc.get(TABLE) or []
    for number in doc.get(SERIALS) or []:
        if not number.get("serial_number"):
            continue
        index = int(number.get("inventory_row") or 0)
        bin_ = (inventory[index - 1].get("bin") if 0 < index <= len(inventory) else None) or None
        base = {
            "organization": doc.get("organization"),
            "serial_number": number.serial_number,
            "warehouse": doc.get("warehouse"),
            "bin": bin_,
            "line_no": index,
        }
        rows.append({**base, "state": "shipped", "qty": -1, "direction": "expense"})
        rows.append({**base, "state": "in_stock", "qty": 1, "direction": "receipt"})
    return rows


# ---------------------------------------------------------------- sales and orders


def _sales_document(doc):
    """The sales document of the dimension: the base shipment when given, else this document."""
    base = doc.get("base_shipment")
    return (BASE_DOCTYPE, base) if base else (DOCTYPE, doc.name)


@movements(SALES)
def sales_movements(doc):
    """Storno of the turnover: negative quantity, amount, VAT and cost (the cost of the base shipment)."""
    if not _from_customer(doc):
        return []
    factor = _factor(doc)
    document_type, document = _sales_document(doc)
    rows = []
    for no, row in _rows(doc):
        rows.append(
            {
                "organization": doc.get("organization"),
                "sales_document_type": document_type,
                "sales_document": document,
                "counterparty": doc.get("counterparty"),
                "contract": doc.get("contract"),
                "customer_order": row.get("row_order") or None,
                "item": row.item,
                "item_variant": row.get("item_variant") or None,
                "batch": row.get("batch") or None,
                "warehouse": doc.get("warehouse"),
                "department": doc.get("department"),
                "responsible": doc.get("responsible"),
                "business_line": doc.get("business_line"),
                "currency": doc.get("currency"),
                "qty": -float(_base_qty(row)),
                "amount": -_money(_amount_without_vat(doc, row) * factor),
                "vat_amount": -_money(pricing._dec(row.get("vat_amount")) * factor),
                "amount_currency": -_money(pricing._dec(row.get("total"))),
                "cost": -_money(row_cost(doc, row)) if _is_stock(row) else 0,
                "direction": "receipt",
                "line_no": no,
            }
        )
    return rows


def _is_stock(row) -> bool:
    return frappe.db.get_value("Item", row.item, "item_type") == "stock"


@movements(ORDERS)
def orders_movements(doc):
    """Receipt of the returned quantity into the order balance («Повернути в замовлення»)."""
    if not doc.get("restore_order_balance"):
        return []
    dates: dict = {}
    rows = []
    for no, row in _rows(doc):
        order = row.get("row_order")
        qty = _base_qty(row)
        if not order or qty == 0:
            continue
        if order not in dates:
            dates[order] = frappe.db.get_value("Customer Order", order, "shipment_date")
        rows.append(
            {
                "organization": doc.get("organization"),
                "customer_order": order,
                "item": row.item,
                "item_variant": row.get("item_variant") or None,
                "qty": float(qty),
                "shipment_date": dates[order],
                "direction": "receipt",
                "line_no": no,
            }
        )
    return rows


# ---------------------------------------------------------------- settlements


def _contract(doc):
    if not doc.get("contract"):
        return None
    return frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["settlement_currency", "settlement_mode"], as_dict=True
    )


def _settlement_amount(doc, contract) -> Decimal:
    """The amount of the document in the settlement currency of the contract."""
    from beeone_app.sales.doctype.sales_shipment.sales_shipment_settlement_movements import settlement_amount

    return settlement_amount(doc, contract)


def _debts(doc, by_documents):
    """[(document type, document, order, amount in the settlement currency, amount)]: the debts of the customer with a
    positive balance, the oldest first. Under `by_documents` only the debt of the base shipment is taken."""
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
    if by_documents:
        if not doc.get("base_shipment"):
            return []
        conditions += ["`settlement_document_type` = %(base_type)s", "`settlement_document` = %(base)s"]
        values.update(base_type=BASE_DOCTYPE, base=doc.base_shipment)
    _own_filter(doc, conditions, values)
    found = frappe.db.sql(
        "select `settlement_document_type`, `settlement_document`, `customer_order`, "
        "sum(`amount_currency`), sum(`amount`) from `tabCustomer Settlements` "
        f"where {' and '.join(conditions)} "
        "group by `settlement_document_type`, `settlement_document`, `customer_order` "
        "having sum(`amount_currency`) > 0 "
        "order by min(`posting_date`), min(`creation`)",
        values,
    )
    return [
        (kind or None, document or None, order or None, Decimal(str(cur)), Decimal(str(acc or 0)))
        for kind, document, order, cur, acc in found
    ]


def _settlement_row(doc, key, direction, settlement_type, cur, acc):
    return {
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
        "settlement_document_type": key[0],
        "settlement_document": key[1],
        "customer_order": key[2],
        "settlement_type": settlement_type,
        "amount_currency": _money(cur if direction == "receipt" else -cur),
        "amount": _money(acc if direction == "receipt" else -acc),
        "direction": direction,
    }


@movements(SETTLEMENTS)
def settlement_movements(doc):
    """Expense «Борг» up to the debt of the customer; the excess is the advance (the debt of the firm), a receipt."""
    if not _from_customer(doc) or not doc.get("contract"):
        return []
    contract = _contract(doc)
    total_cur = _settlement_amount(doc, contract)
    total_acc = pricing._dec(doc.get("document_amount")) * _factor(doc)
    if total_cur <= 0:
        return []
    by_documents = bool(contract) and contract.settlement_mode == BY_DOCUMENTS
    rows = []
    left_cur = total_cur
    for kind, document, order, debt_cur, debt_acc in _debts(doc, by_documents):
        if left_cur <= EPSILON:
            break
        take = min(debt_cur, left_cur)
        take_acc = debt_acc if take == debt_cur else debt_acc * take / debt_cur
        rows.append(_settlement_row(doc, (kind, document, order), "expense", "debt", take, take_acc))
        left_cur -= take
    if left_cur > EPSILON:
        key = (DOCTYPE, doc.name, None) if by_documents else (None, None, None)
        rows.append(_settlement_row(doc, key, "receipt", "advance", left_cur, total_acc * left_cur / total_cur))
    return rows


# ---------------------------------------------------------------- income and expenses


def _item_by_id(predefined_id):
    return frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id})


@movements(INCOME)
def income_movements(doc):
    """Storno of the income (negative amount without VAT) and of the cost of the returned stock."""
    if not _from_customer(doc):
        return []
    factor = _factor(doc)
    revenue, cost_item = _item_by_id(REVENUE_ITEM), _item_by_id(COST_ITEM)
    base = {
        "organization": doc.get("organization"),
        "department": doc.get("department"),
        "business_line": doc.get("business_line"),
        "direction": "receipt",
    }
    rows = []
    for no, row in _rows(doc):
        order = row.get("row_order") or None
        dims = {"order_type": "Customer Order" if order else None, "order": order, "line_no": no}
        rows.append(
            {
                **base,
                **dims,
                "income_expense_item": revenue,
                "income": -_money(_amount_without_vat(doc, row) * factor),
            }
        )
        if _is_stock(row):
            cost = _money(row_cost(doc, row))
            if cost:
                rows.append({**base, **dims, "income_expense_item": cost_item, "expense": -cost})
    return rows


# ---------------------------------------------------------------- VAT first event and the book


def _is_vat_payer(doc) -> bool:
    from beeone_app.money.doctype.cash_payment.cash_payment_form import is_vat_payer

    return is_vat_payer(doc.get("organization"), doc.get("posting_date"))


@movements(FIRST_EVENT)
def first_event_movements(doc):
    """Expense (direction «Видані») of the VAT not yet invoiced for the base shipment; nothing when the tax invoice
    is already issued (the correction calculation is created on the document then)."""
    if not _from_customer(doc) or not doc.get("base_shipment") or not _is_vat_payer(doc):
        return []
    if not frappe.db.get_value("Counterparty", doc.get("counterparty"), "itn"):
        return []
    factor = _factor(doc)
    per_rate: dict = {}
    for row in doc.get(TABLE) or []:
        vat = pricing._dec(row.get("vat_amount")) * factor
        if not row.get("item") or vat == 0:
            continue
        entry = per_rate.setdefault(row.get("vat_rate"), [Decimal(0), Decimal(0)])
        entry[0] += _amount_without_vat(doc, row) * factor
        entry[1] += vat
    rows = []
    for rate, (base, vat) in per_rate.items():
        left = frappe.db.sql(
            "select `event_kind`, `counterparty`, `contract`, min(`event_date`), sum(`base`), sum(`vat_amount`) "
            "from `tabVAT First Event` where `organization` = %s and `direction` = 'issued' "
            "and `event_document_type` = %s and `event_document` = %s and coalesce(`vat_rate`, '') = %s "
            "group by `event_kind`, `counterparty`, `contract` having sum(`vat_amount`) > 0",
            (doc.get("organization"), BASE_DOCTYPE, doc.base_shipment, rate or ""),
        )
        for kind, counterparty, contract, event_date, left_base, left_vat in left:
            left_base, left_vat = Decimal(str(left_base or 0)), Decimal(str(left_vat or 0))
            take_vat = min(vat, left_vat)
            if take_vat <= EPSILON:
                continue
            take_base = min(base, left_base) if vat == take_vat else left_base * take_vat / left_vat
            rows.append(
                {
                    "organization": doc.get("organization"),
                    "direction": "issued",
                    "counterparty": counterparty,
                    "contract": contract,
                    "event_document_type": BASE_DOCTYPE,
                    "event_document": doc.base_shipment,
                    "vat_rate": rate,
                    "event_kind": kind,
                    "base": -_money(take_base),
                    "vat_amount": -_money(take_vat),
                    "event_date": event_date,
                    "movement": "expense",
                }
            )
            vat -= take_vat
            base -= take_base
            break
    return rows


@movements(BOOK)
def book_movements(doc):
    """A sole proprietor on the general system: storno of the expense on the cost of the returned stock."""
    if not _from_customer(doc):
        return []
    # current_tax_system is a virtual field of Organization: the system comes from the accounting policy on the date
    kind = frappe.db.get_value("Organization", doc.get("organization"), "legal_entity_kind")
    if kind != "individual_entrepreneur":
        return []
    system = frappe.db.get_value(
        "Accounting Policy",
        {"organization": doc.get("organization"), "valid_from": ("<=", doc.get("posting_date"))},
        "tax_system",
        order_by="valid_from desc",
    )
    if system != "general":
        return []
    item = _item_by_id(COST_ITEM)
    rows = []
    for no, row in _stock_rows(doc):
        cost = _money(row_cost(doc, row))
        if not cost:
            continue
        rows.append(
            {
                "organization": doc.get("organization"),
                "entry_kind": "expense",
                "counterparty": doc.get("counterparty"),
                "item": item,
                "amount": -cost,
                "vat_amount": 0,
                "entry_date": doc.get("posting_date"),
                "direction": "receipt",
                "line_no": no,
            }
        )
    return rows
