# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Consignor Report: movements of the registers (ZAK-012).

Source of truth: docs/закупівлі/звіт-комітенту.md («Рухи по регістрах»), docs/склад/регістр-запаси-на-комісії.md,
docs/закупівлі/регістр-закупівлі.md, docs/взаєморозрахунки/регістр-розрахунки-з-постачальниками.md,
docs/фінанси/регістр-доходи-і-витрати.md.

* «Запаси на комісії»: an expense `accepted` / `sold` («продано, звіт не складено») of every row in base units
  (`qty × conversion_factor`); the amount is the acceptance value (amount / quantity of that balance).
* «Закупівлі»: a turnover (+) per row of the part payable to the consignor (`total − row_commission_amount`): the
  amount without VAT, the VAT (proportional to the row `vat_amount`), the amount in the document currency.
* «Розрахунки з постачальниками»: a receipt «Борг» for `payable_amount` in the settlement currency of the contract;
  under «за договором» the advances paid to the consignor are offset first, under «за документами» the key is the report.
* «Доходи і витрати»: income = `commission_amount` (article «Комісійна винагорода (дохід)»), the department of the
  document and the default line of business.
* The VAT credit is written by the incoming tax invoice, the accounting entries by the ledger subsystem.

An expense is written with a negative quantity and amount, a receipt with a positive one. Cancelling (the return of the
rows to «Продано, звіт не складено») and editing in place are done by the platform from the lists returned here.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

DOCTYPE = "Consignor Report"
TABLE = "inventory"
CONSIGNMENT = "Consignment Stock"
PURCHASES = "Purchases Register"
SETTLEMENTS = "Supplier Settlements"
INCOME = "Income Expense"
MOVEMENT_REGISTERS = [CONSIGNMENT, PURCHASES, SETTLEMENTS, INCOME]
BY_DOCUMENTS = "by_documents"
COMMISSION_ITEM = "commission_income"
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


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


def _factor(doc) -> Decimal:
    """Document currency → accounting currency."""
    return (_dec(doc.get("exchange_rate")) or Decimal(1)) / (_dec(doc.get("exchange_multiplicity")) or Decimal(1))


def _base_qty(row) -> Decimal:
    return _dec(row.get("qty")) * _dec(row.get("conversion_factor") or 1)


def _rows(doc):
    """[(row number, row)] of the rows with an item and a quantity."""
    return [
        (no, row)
        for no, row in enumerate(doc.get(TABLE) or [], start=1)
        if row.get("item") and _base_qty(row) > 0
    ]


def _payable_row(row) -> Decimal:
    """The part of the row payable to the consignor: the sale amount less the firm's commission."""
    return _dec(row.get("total")) - _dec(row.get("row_commission_amount"))


def _payable(doc) -> Decimal:
    return sum((_payable_row(row) for _no, row in _rows(doc)), Decimal(0))


def _unit_value(doc, row) -> Decimal:
    """Acceptance value of a base unit: amount / quantity of the «accepted, sold» balance of the contract (without
    this document, so the balance is read «before the document» on posting and editing in place)."""
    conditions = ["`kind` = 'accepted'", "`state` = 'sold'", "`organization` = %(organization)s",
        "`counterparty` = %(counterparty)s", "`contract` = %(contract)s", "`item` = %(item)s"]
    values = {"organization": doc.get("organization"), "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"), "item": row.item}
    for key in ("item_variant", "batch"):
        if row.get(key):
            conditions.append(f"`{key}` = %({key})s")
            values[key] = row.get(key)
        else:
            conditions.append(f"(`{key}` IS NULL OR `{key}` = '')")
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=DOCTYPE)
    result = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabConsignment Stock` "
        f"where {' and '.join(conditions)}",
        values,
    )
    qty, amount = (_dec(result[0][0]), _dec(result[0][1])) if result else (Decimal(0), Decimal(0))
    return amount / qty if qty > 0 else Decimal(0)


# ---------------------------------------------------------------- consigned stock, purchases


def consignment_movements(doc):
    """Expense «accepted, sold»: the sold rows are formalized by the report."""
    return [
        {
            "organization": doc.get("organization"),
            "kind": "accepted",
            "state": "sold",
            "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"),
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "qty": -float(_base_qty(row)),
            "amount": -_money(_base_qty(row) * _unit_value(doc, row)),
            "direction": "expense",
            "line_no": no,
        }
        for no, row in _rows(doc)
    ]


def purchases_movements(doc):
    """Turnover of the payable part: the amount without VAT, the VAT and the amount in the document currency."""
    factor = _factor(doc)
    rows = []
    for no, row in _rows(doc):
        payable = _payable_row(row)
        total = _dec(row.get("total"))
        vat = _dec(row.get("vat_amount")) * payable / total if total else Decimal(0)
        rows.append({
            "organization": doc.get("organization"),
            "purchase_document_type": DOCTYPE,
            "purchase_document": doc.name,
            "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"),
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "department": doc.get("department"),
            "responsible": doc.get("responsible"),
            "currency": doc.get("currency"),
            "qty": float(_base_qty(row)),
            "amount": _money((payable - vat) * factor),
            "vat_amount": _money(vat * factor),
            "amount_currency": _money(payable - vat),
            "direction": "receipt",
            "line_no": no,
        })
    return rows


# ---------------------------------------------------------------- settlements


def _advances(doc):
    """Advances paid to the consignor under the contract with a positive balance, the oldest first; without this document."""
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
    """Receipt «Борг» for `payable_amount`; under «за договором» the advances of the contract are offset first."""
    payable = _dec(doc.get("payable_amount")) or _payable(doc)
    if payable <= 0 or not doc.get("contract"):
        return []
    contract = frappe.db.get_value("Counterparty Contract", doc.contract, ["settlement_currency", "settlement_mode"],
        as_dict=True)
    debt_acc = payable * _factor(doc)
    debt_cur = payable
    if contract and contract.settlement_currency and contract.settlement_currency != doc.get("currency"):
        from beeone_app.sales.doctype.customer_order import pricing

        rate, multiplicity = pricing._currency_rate(contract.settlement_currency, doc.get("posting_date"))
        debt_cur = debt_acc / (_dec(rate) / (_dec(multiplicity) or Decimal(1)))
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


# ---------------------------------------------------------------- income


def income_movements(doc):
    """Income = the firm's commission (article «Комісійна винагорода (дохід)»)."""
    commission = _dec(doc.get("commission_amount"))
    if commission <= 0:
        commission = sum((_dec(row.get("row_commission_amount")) for _no, row in _rows(doc)), Decimal(0))
    item = frappe.db.get_value("Income Expense Item", {"predefined_id": COMMISSION_ITEM}, "name")
    line = frappe.db.get_single_value("BeeOne Settings", "default_business_line")
    if commission <= 0 or not item or not line:
        return []
    return [{"organization": doc.get("organization"), "department": doc.get("department"), "business_line": line,
        "income_expense_item": item, "income": _money(commission * _factor(doc)), "direction": "receipt",
        "line_no": 0}]


def make_movements(doc) -> dict[str, list[dict]]:
    """{register: rows} of the posted Consignor Report."""
    return {
        CONSIGNMENT: consignment_movements(doc),
        PURCHASES: purchases_movements(doc),
        SETTLEMENTS: settlement_movements(doc),
        INCOME: income_movements(doc),
    }
