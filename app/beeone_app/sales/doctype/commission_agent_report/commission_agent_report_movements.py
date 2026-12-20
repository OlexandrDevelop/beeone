# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Commission Agent Report: movements of the registers (PRD-189).

Source of truth: docs/продажі/звіт-комісіонера.md («Рухи по регістрах»; «Скасування проведення і повторне
проведення»), docs/склад/регістр-запаси-на-комісії.md, docs/взаєморозрахунки/регістр-розрахунки-з-покупцями.md,
docs/фінанси/регістр-доходи-і-витрати.md.

* «Запаси на комісії»: an expense `transferred` / `on_hand` of the sold rows (base units, `qty × conversion_factor`);
  the amount is the cost at which the stock was transferred (amount / quantity of the balance under the contract).
* «Продажі»: a turnover of every row, the counterparty is the commission agent, `cost` is the transfer cost.
* «Розрахунки з покупцями»: a receipt «Борг» for `payable_amount` in the settlement currency of the contract; under
  `by_contract` the advances of the commission agent are offset first, under `by_documents` the key is this document.
* «Доходи і витрати»: income = the amount without VAT (article «Виручка від реалізації»); expenses = the transfer
  cost («Собівартість реалізації») and `commission_amount` («Комісійна винагорода (витрата)»).
* Serial numbers are not written (the number stays «Відвантажено»).

An expense is written with a negative quantity and amount, a receipt with a positive one. Cancelling and editing in
place are done by the platform from the lists returned by `make_movements`. The accounting entries are separate
and are not written here.
* «ПДВ: перша подія» (T-3049, ПКУ ст. 187.1, 189.4): a receipt «issued» / «goods_shipment» per shipment date of the rows
  (`shipment_date`, the date of the report when empty) and VAT rate; the VAT is the part not covered by earlier payments
  of the deal; the event date is the shipment date, not the date of the report. The buyer is unknown to the principal,
  so the tax number of the buyer is not checked.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Commission Agent Report"
TABLE = "inventory"
CONSIGNMENT = "Consignment Stock"
SALES = "Sales Register"
SETTLEMENTS = "Customer Settlements"
INCOME = "Income Expense"
FIRST_EVENT = "VAT First Event"
MOVEMENT_REGISTERS = [CONSIGNMENT, SALES, SETTLEMENTS, INCOME, FIRST_EVENT]
EVENT_KIND = "goods_shipment"  # «Відвантаження»
BY_DOCUMENTS = "by_documents"
REVENUE_ITEM = "sales_revenue"
COST_ITEM = "cost_of_goods"
COMMISSION_ITEM = "commission_expense"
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


def _money(value) -> float:
    return float(Decimal(str(value)).quantize(MONEY, rounding=ROUND_HALF_UP))


def _factor(doc) -> Decimal:
    """Rate of the document to the accounting currency: `exchange_rate / exchange_multiplicity`."""
    return pricing._dec(doc.get("exchange_rate") or 1) / pricing._dec(doc.get("exchange_multiplicity") or 1)


def _base_qty(row) -> Decimal:
    return pricing._dec(row.get("qty")) * pricing._dec(row.get("conversion_factor") or 1)


def _amount_without_vat(doc, row) -> Decimal:
    amount = pricing._dec(row.get("amount"))
    if doc.get("amount_includes_vat"):
        amount -= pricing._dec(row.get("vat_amount"))
    return amount


def _rows(doc):
    """[(row number, row)] of the rows with an item and a quantity."""
    return [
        (no, row)
        for no, row in enumerate(doc.get(TABLE) or [], start=1)
        if row.get("item") and _base_qty(row) != 0
    ]


def _not_own(doc, conditions, values):
    """Exclude the rows of this document: the balance is read «before the document» (posting and editing in place)."""
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=DOCTYPE)


def _transfer_unit_cost(doc, row) -> Decimal:
    """Cost of a base unit at which the row was transferred to the commission agent (balance amount / quantity)."""
    filters = {
        "organization": doc.get("organization"),
        "kind": "transferred",
        "state": "on_hand",
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
        "item": row.item,
        "item_variant": row.get("item_variant") or None,
        "batch": row.get("batch") or None,
    }
    conditions, values = [], {}
    for key, value in filters.items():
        if value in (None, ""):
            conditions.append(f"(`{key}` IS NULL OR `{key}` = '')")
        else:
            conditions.append(f"`{key}` = %({key})s")
            values[key] = value
    _not_own(doc, conditions, values)
    rows = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabConsignment Stock` "
        f"where {' and '.join(conditions)}",
        values,
    )
    qty, amount = rows[0] if rows else (0, 0)
    qty, amount = Decimal(str(qty or 0)), Decimal(str(amount or 0))
    return amount / qty if qty > 0 else Decimal(0)


def _costs(doc):
    """{row number: cost of the row} of the transfer cost."""
    return {no: _base_qty(row) * _transfer_unit_cost(doc, row) for no, row in _rows(doc)}


# ---------------------------------------------------------------- consigned stock and sales


def consignment_movements(doc):
    """Expense «transferred, on hand» of every sold row."""
    costs = _costs(doc)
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
            "amount": -_money(costs[no]),
            "direction": "expense",
            "line_no": no,
        }
        for no, row in _rows(doc)
    ]


def sales_movements(doc):
    """Turnover of every row: the amount without VAT, the VAT and the transfer cost."""
    factor = _factor(doc)
    costs = _costs(doc)
    return [
        {
            "organization": doc.get("organization"),
            "sales_document_type": DOCTYPE,
            "sales_document": doc.name,
            "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"),
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "department": doc.get("department"),
            "responsible": doc.get("responsible"),
            "business_line": doc.get("business_line"),
            "currency": doc.get("currency"),
            "qty": float(_base_qty(row)),
            "amount": _money(_amount_without_vat(doc, row) * factor),
            "vat_amount": _money(pricing._dec(row.get("vat_amount")) * factor),
            "amount_currency": _money(pricing._dec(row.get("total"))),
            "cost": _money(costs[no]),
            "direction": "receipt",
            "line_no": no,
        }
        for no, row in _rows(doc)
    ]


# ---------------------------------------------------------------- settlements


def _advances(doc):
    """[(document type, document, order, amount in the settlement currency, amount)]: the advances of the contract
    with a positive balance, the oldest first."""
    conditions = [
        "`organization` = %(organization)s",
        "`counterparty` = %(counterparty)s",
        "`contract` = %(contract)s",
        "`settlement_type` = 'advance'",
    ]
    values = {
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
    }
    _not_own(doc, conditions, values)
    rows = frappe.db.sql(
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
        for kind, document, order, cur, acc in rows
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


def settlement_movements(doc):
    """Receipt «Борг» for `payable_amount`; under `by_contract` the advances are offset first."""
    payable = pricing._dec(doc.get("payable_amount"))
    if payable <= 0 or not doc.get("contract"):
        return []
    contract = frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["settlement_currency", "settlement_mode"], as_dict=True
    )
    debt_acc = payable * _factor(doc)
    currency = contract.settlement_currency if contract else None
    if not currency or currency == doc.get("currency"):
        debt_cur = payable
    else:
        rate, multiplicity = pricing._currency_rate(currency, doc.get("posting_date"))
        debt_cur = debt_acc / (rate / multiplicity)
    by_documents = bool(contract) and contract.settlement_mode == BY_DOCUMENTS
    key = (DOCTYPE, doc.name, None) if by_documents else (None, None, None)
    rows = []
    left_cur, left_acc = debt_cur, debt_acc
    if not by_documents:
        for kind, document, order, adv_cur, adv_acc in _advances(doc):
            if left_cur <= EPSILON:
                break
            take = min(adv_cur, left_cur)
            take_acc = adv_acc if take == adv_cur else adv_acc * take / adv_cur
            rows.append(_settlement_row(doc, (kind, document, order), "expense", "advance", take, take_acc))
            left_acc -= debt_acc * take / debt_cur
            left_cur -= take
        if left_cur <= EPSILON:
            return rows
    rows.append(_settlement_row(doc, key, "receipt", "debt", left_cur, left_acc))
    return rows


# ---------------------------------------------------------------- income and expenses


def income_movements(doc):
    """Income = the amount without VAT; expenses = the transfer cost and the commission."""
    factor = _factor(doc)
    base = {
        "organization": doc.get("organization"),
        "department": doc.get("department"),
        "business_line": doc.get("business_line"),
        "direction": "receipt",
    }

    def item(predefined_id):
        return frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id})

    revenue, cost_item, commission_item = item(REVENUE_ITEM), item(COST_ITEM), item(COMMISSION_ITEM)
    costs = _costs(doc)
    rows = []
    for no, row in _rows(doc):
        rows.append(
            {
                **base,
                "income_expense_item": revenue,
                "income": _money(_amount_without_vat(doc, row) * factor),
                "line_no": no,
            }
        )
        if costs[no]:
            rows.append({**base, "income_expense_item": cost_item, "expense": _money(costs[no]), "line_no": no})
    commission = pricing._dec(doc.get("commission_amount")) * factor
    if commission:
        rows.append({**base, "income_expense_item": commission_item, "expense": _money(commission), "line_no": 0})
    return rows


def first_event_movements(doc) -> list[dict]:
    """Receipt «issued» of the VAT first event per (shipment date, VAT rate); empty for a non-payer or a non-taxable report."""
    from beeone_app.company.policy import is_vat_payer
    from beeone_app.company.settings import is_enabled
    from beeone_app.ledger.postings import commission_agent_report as zkn

    if not is_enabled("use_vat_accounting") or doc.get("vat_taxation") != "taxable":
        return []
    rows = [row for _no, row in _rows(doc) if pricing._dec(row.get("vat_amount")) > 0]
    if not rows:
        return []
    # the same parts of the rows as ЗКН-2: the prepayment covers the earliest shipments first, the rest is the first event
    parts = zkn._row_parts(doc, rows)
    factor = _factor(doc)
    grouped: dict = {}
    for row in rows:
        day = str(row.get("shipment_date") or doc.get("posting_date"))
        if not is_vat_payer(doc.get("organization"), day):
            continue
        vat = pricing._dec(row.get("vat_amount"))
        first = pricing._dec(parts[int(row.get("idx") or 0)][0])
        entry = grouped.setdefault((day, row.get("vat_rate")), [Decimal(0), Decimal(0)])
        entry[0] += _amount_without_vat(doc, row) * first / vat
        entry[1] += first
    return [
        {
            "organization": doc.get("organization"),
            "direction": "issued",
            "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"),
            "event_document_type": DOCTYPE,
            "event_document": doc.name,
            "vat_rate": rate,
            "event_kind": EVENT_KIND,
            "base": _money(base * factor),
            "vat_amount": _money(vat * factor),
            "event_date": day,
            "movement": "receipt",
        }
        for (day, rate), (base, vat) in sorted(grouped.items(), key=lambda kv: kv[0][0])
        if _money(vat * factor)
    ]


def make_movements(doc) -> dict[str, list[dict]]:
    """Rows of every register of the document: the list the platform posts, cancels and rewrites."""
    return {
        CONSIGNMENT: consignment_movements(doc),
        SALES: sales_movements(doc),
        SETTLEMENTS: settlement_movements(doc),
        INCOME: income_movements(doc),
        FIRST_EVENT: first_event_movements(doc),
    }
