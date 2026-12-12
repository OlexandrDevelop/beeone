# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Retail Sales Report Doc: movements of the registers (ROZ-091).

Source of truth: docs/роздріб/звіт-про-роздрібні-продажі.md («Рухи по регістрах»; «Скасування проведення і повторне
проведення»).

Only a non-automated report writes «Запаси», «Запаси на складах», «Продажі», «Грошові кошти» and «Розрахунки з
еквайрерами»; an automated one does not duplicate the movements of its receipts and returns (empty lists).

* «Запаси»: an expense of every stock row from the warehouse of the report; the amount is the cost at the average
  of the balance before the document (the balance is read without the rows of this very document).
* «Запаси на складах»: an expense of the physical stock of the same rows.
* «Продажі»: a turnover (+) of every row: `qty`, the amount without VAT, the VAT; `cost` = 0 (set when the month is
  closed); the sales document is this report.
* «Грошові кошти»: a receipt into `cash_box` for `sales_cash`.
* «Розрахунки з еквайрерами»: a receipt per acquiring agreement for the `amount` of «Оплата карткою».

Amounts are in the accounting currency (the document has no rate). An expense is written with a negative quantity
and amount, a receipt with a positive one. Cancelling and editing in place are done by the platform from the lists
returned by `make_movements`.

* «ПДВ: перша подія» (both modes): a receipt «issued» per VAT rate (event «Відвантаження товарів», the retail buyer of the
  report) when VAT accounting is on, the organization is a VAT payer and the VAT is not zero.

The accounting entries and the income and expense book are separate registers of the same section and are not written
here.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

DOCTYPE = "Retail Sales Report Doc"
TABLE = "inventory"
CARDS = "card_payments"
NON_AUTOMATED = "non_automated"
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
SALES = "Sales Register"
CASH = "Cash Balance"
ACQUIRING = "Acquiring Settlements"
FIRST_EVENT = "VAT First Event"
MOVEMENT_REGISTERS = [STOCK, IN_WAREHOUSES, SALES, CASH, ACQUIRING, FIRST_EVENT, "Income Expense", "Management Entry"]
MONEY = Decimal("0.01")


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


def _money(value) -> float:
    return float(_dec(value).quantize(MONEY, rounding=ROUND_HALF_UP))


def _base_qty(row) -> Decimal:
    return _dec(row.get("qty")) * _dec(row.get("conversion_factor") or 1)


def _applies(doc) -> bool:
    return doc.get("operation_kind") == NON_AUTOMATED


def _rows(doc):
    """[(row number, row)] of the stock rows with a non-zero quantity."""
    result = []
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        if not row.get("item") or _base_qty(row) == 0:
            continue
        if frappe.db.get_value("Item", row.item, "item_type") == "stock":
            result.append((no, row))
    return result


def _unit_cost(doc, row) -> Decimal:
    """Average cost of a base unit before the document (the rows of this document are excluded)."""
    conditions = ["`organization` = %(organization)s", "`warehouse` = %(warehouse)s", "`item` = %(item)s"]
    values = {"organization": doc.get("organization"), "warehouse": doc.get("warehouse"), "item": row.item}
    for key in ("item_variant", "batch"):
        if row.get(key):
            conditions.append(f"`{key}` = %({key})s")
            values[key] = row.get(key)
        elif key == "item_variant":
            conditions.append("(`item_variant` IS NULL OR `item_variant` = '')")
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=DOCTYPE)
    found = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabStock` where {' and '.join(conditions)}",
        values,
    )
    qty, amount = (_dec(found[0][0]), _dec(found[0][1])) if found else (Decimal(0), Decimal(0))
    return amount / qty if qty > 0 else Decimal(0)


def _amount_without_vat(doc, row) -> Decimal:
    amount = _dec(row.get("amount"))
    if doc.get("amount_includes_vat"):
        amount -= _dec(row.get("vat_amount"))
    return amount


def _currency(doc, cash_box=None):
    from beeone_app.company.doctype.bank_account.bank_account_form import accounting_currency

    return (frappe.db.get_value("Cash Box", cash_box, "currency") if cash_box else None) or accounting_currency()


# ---------------------------------------------------------------- the registers


def stock_movements(doc):
    if not _applies(doc):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse"),
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "qty": -float(_base_qty(row)),
            "amount": -_money(_base_qty(row) * _unit_cost(doc, row)),
            "direction": "expense",
            "line_no": no,
        }
        for no, row in _rows(doc)
    ]


def in_warehouses_movements(doc):
    if not _applies(doc):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse"),
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "qty": -float(_base_qty(row)),
            "direction": "expense",
            "line_no": no,
        }
        for no, row in _rows(doc)
    ]


def sales_movements(doc):
    if not _applies(doc):
        return []
    currency = _currency(doc)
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
            "warehouse": doc.get("warehouse"),
            "business_line": doc.get("business_line"),
            "currency": currency,
            "qty": float(_base_qty(row)),
            "amount": _money(_amount_without_vat(doc, row)),
            "vat_amount": _money(row.get("vat_amount")),
            "amount_currency": _money(row.get("total")),
            "cost": 0,
            "direction": "receipt",
            "line_no": no,
        }
        for no, row in _rows(doc)
    ]


def cash_movements(doc):
    """Receipt into the cash box of the organization for the cash sales."""
    amount = _money(doc.get("sales_cash"))
    if not _applies(doc) or not doc.get("cash_box") or amount <= 0:
        return []
    return [
        {
            "organization": doc.get("organization"),
            "cash_kind": "cash",
            "cash_account_type": "Cash Box",
            "cash_account": doc.cash_box,
            "currency": _currency(doc, doc.cash_box),
            "amount_currency": amount,
            "amount": amount,
            "counterparty": doc.get("counterparty"),
            "direction": "receipt",
        }
    ]


def acquiring_movements(doc):
    """Receipt per acquiring agreement for every row of «Оплата карткою»."""
    if not _applies(doc):
        return []
    rows = []
    for no, row in enumerate(doc.get(CARDS) or [], start=1):
        amount = _money(row.get("amount"))
        if not row.get("acquiring_contract") or amount <= 0:
            continue
        rows.append(
            {
                "organization": doc.get("organization"),
                "acquiring_terminal": row.acquiring_contract,
                "currency": frappe.db.get_value("Acquiring Terminal", row.acquiring_contract, "currency")
                or _currency(doc),
                "settlement_document_type": DOCTYPE,
                "settlement_document": doc.name,
                "amount_currency": amount,
                "amount": amount,
                "direction": "receipt",
                "line_no": no,
            }
        )
    return rows


def first_event_movements(doc):
    """One receipt per VAT rate with the base (amount without VAT) and the VAT of the rows; for both modes."""
    from beeone_app.company.policy import is_vat_payer
    from beeone_app.company.settings import is_enabled

    if not is_enabled("use_vat_accounting") or not is_vat_payer(doc.get("organization"), doc.get("posting_date")):
        return []
    per_rate: dict = {}
    for row in doc.get(TABLE) or []:
        vat = _dec(row.get("vat_amount"))
        if not row.get("item") or vat == 0:
            continue
        entry = per_rate.setdefault(row.get("vat_rate"), [Decimal(0), Decimal(0)])
        entry[0] += _amount_without_vat(doc, row)
        entry[1] += vat
    return [
        {
            "organization": doc.get("organization"),
            "direction": "issued",
            "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"),
            "event_document_type": DOCTYPE,
            "event_document": doc.name,
            "vat_rate": rate,
            "event_kind": "goods_shipment",
            "base": _money(base),
            "vat_amount": _money(vat),
            "event_date": doc.get("posting_date"),
            "movement": "receipt",
        }
        for rate, (base, vat) in per_rate.items()
    ]


def make_movements(doc) -> dict[str, list[dict]]:
    """Rows of every register of the document: the list the platform posts, cancels and rewrites."""
    result = {
        STOCK: stock_movements(doc),
        IN_WAREHOUSES: in_warehouses_movements(doc),
        SALES: sales_movements(doc),
        CASH: cash_movements(doc),
        ACQUIRING: acquiring_movements(doc),
        FIRST_EVENT: first_event_movements(doc),
    }
    # УП-РЗ-1…3 of a non-automated report (an automated one has the entries of its receipts and returns)
    from beeone_app.finance.management_postings import retail_entries, retail_income_expense

    result["Management Entry"] = retail_entries(doc, result)
    result["Income Expense"] = retail_income_expense(doc, result["Management Entry"])
    return result
