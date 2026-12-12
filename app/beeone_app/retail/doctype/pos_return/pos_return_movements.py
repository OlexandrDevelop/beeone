# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""POS Return: movements of the registers (ROZ-110…ROZ-116).

Source of truth: docs/роздріб/повернення-по-чеку.md («Рухи по регістрах»). Movements exist only for the statuses
«Фіскалізовано» and «Очікує відправки». Quantities are in base units (`qty × conversion_factor`).

* «Запаси» / «Запаси на складах»: a receipt of the rows with `restock`; the cost is the one at which the goods were
  sold, taken from the movements of «Запаси» of the receipt of the basis (a cost is the same unit cost × the quantity).
* «Серійні номери в запасах»: the numbers go back from the state «Відвантажено» to «На складі».
* «Продажі»: a turnover with negative `qty`, `amount`, `vat_amount`, `amount_currency`, `cost`; the sales document is
  this return (the receipt is the basis in the header).
* «Гроші в касах РРО»: an expense for the cash part of the refund; the balance must not go negative.
* «Розрахунки з еквайрерами»: an expense for the card part of the refund.
* «Книга обліку доходів і витрат»: only a sole proprietor on the general system or on the single tax, a legal entity
  on the single tax of group 3: a receipt with a negative amount (storno of the income by the refunded payment);
  on the general system also the storno of the cost of the restocked goods.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.retail import posting_sales, posting_stock, tax_adapter

DOCTYPE = "POS Return"
RECEIPT_DOCTYPE = "POS Receipt"
TABLE = "inventory"
SERIALS = "serial_numbers"
PAYMENTS = "payments"
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
SERIAL_STOCK = "Serial Numbers Stock"
SALES = "Sales Register"
POS_CASH = "POS Cash Register"
ACQUIRING = "Acquiring Settlements"
BOOK = "Tax Book Entry"
MOVEMENT_REGISTERS = [STOCK, IN_WAREHOUSES, SERIAL_STOCK, SALES, POS_CASH, ACQUIRING, BOOK, "Income Expense", "Management Entry"]
REVENUE_ITEM = "sales_revenue"
COST_ITEM = "cost_of_goods"
MONEY = Decimal("0.01")
NOT_ENOUGH_CASH = "У касі РРО недостатньо готівки для повернення: залишок {0}"


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps registers declared by other parts)."""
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


def _paid(doc, kind: str) -> Decimal:
    return sum((_dec(r.get("amount")) for r in doc.get(PAYMENTS) or [] if r.get("payment_kind") == kind), Decimal(0))


# ---------------------------------------------------------------- stock


def _sold_unit_cost(doc, item, variant, batch) -> Decimal:
    """Cost of a base unit by which the receipt of the basis wrote the goods off (0 when it is not found)."""
    if not doc.get("receipt"):
        return Decimal(0)
    conditions = ["`registrar_type` = %(type)s", "`registrar` = %(receipt)s", "`item` = %(item)s"]
    values = {"type": RECEIPT_DOCTYPE, "receipt": doc.receipt, "item": item}
    if variant:
        conditions.append("`item_variant` = %(variant)s")
        values["variant"] = variant
    else:
        conditions.append("(`item_variant` IS NULL OR `item_variant` = '')")
    if batch:
        conditions.append("`batch` = %(batch)s")
        values["batch"] = batch
    found = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabStock` where {' and '.join(conditions)}",  # noqa: S608
        values,
    )
    qty, amount = (_dec(found[0][0]), _dec(found[0][1])) if found else (Decimal(0), Decimal(0))
    return amount / qty if qty else Decimal(0)


def _stock_parts(doc):
    """[(row number, item, variant, batch, base qty)] of the rows to restock (components for a set)."""
    parts = []
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        if not row.get("item") or not row.get("restock"):
            continue
        for component, item, variant, qty in posting_stock.expand_row(row):
            if qty <= 0 or frappe.db.get_value("Item", item, "item_type") != "stock":
                continue
            parts.append((no, item, variant, None if component else row.get("batch") or None, qty))
    return parts


def stock_rows(doc) -> list[dict]:
    return [
        {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse"),
            "item": item,
            "item_variant": variant,
            "batch": batch,
            "customer_order": None,
            "production_order": None,
            "qty": float(qty),
            "amount": _money(qty * _sold_unit_cost(doc, item, variant, batch)),
            "direction": "receipt",
            "line_no": no,
        }
        for no, item, variant, batch, qty in _stock_parts(doc)
    ]


def in_warehouses_rows(doc) -> list[dict]:
    if posting_stock._order_warehouse(doc):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse"),
            "bin": None,
            "item": item,
            "item_variant": variant,
            "batch": batch,
            "qty": float(qty),
            "direction": "receipt",
            "line_no": no,
        }
        for no, item, variant, batch, qty in _stock_parts(doc)
    ]


def serial_rows(doc) -> list[dict]:
    rows = []
    for number in doc.get(SERIALS) or []:
        if not number.get("serial_number"):
            continue
        base = {
            "organization": doc.get("organization"),
            "serial_number": number.serial_number,
            "warehouse": doc.get("warehouse"),
            "bin": None,
            "line_no": int(number.get("inventory_row") or 0),
        }
        rows.append({**base, "state": "shipped", "qty": -1, "direction": "expense"})
        rows.append({**base, "state": "in_stock", "qty": 1, "direction": "receipt"})
    return rows


# ---------------------------------------------------------------- sales


def sales_rows(doc) -> list[dict]:
    """The rows of the sales of the receipt with the opposite sign; the sales document is this return."""
    rows = []
    responsible = posting_sales._responsible(doc)
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        if not row.get("item"):
            continue
        item_type = frappe.db.get_value("Item", row.item, "item_type")
        vat = _dec(row.get("vat_amount"))
        amount = _dec(row.get("amount")) - vat  # the price of the return includes VAT
        total = _dec(row.get("total"))
        if item_type == "bundle":
            expanded = posting_stock.expand_row(row)
            if expanded[0][0] is None:
                continue
            shares = posting_sales._shares(doc, expanded)
            parts = list(zip(*[posting_sales._split(v, shares) for v in (amount, vat, total)], strict=True))
            lines = [
                (item, variant, qty, *part)
                for (_c, item, variant, qty), part in zip(expanded, parts, strict=True)
                if frappe.db.get_value("Item", item, "item_type") in posting_sales.SALE_ITEM_TYPES
            ]
        elif item_type in posting_sales.SALE_ITEM_TYPES:
            lines = [
                (row.item, row.get("item_variant") or None, posting_stock._base_qty(row))
                + tuple(Decimal(str(_money(v))) for v in (amount, vat, total))
            ]
        else:
            continue
        for item, variant, qty, line_amount, line_vat, line_total in lines:
            rows.append(
                {
                    "organization": doc.get("organization"),
                    "sales_document_type": DOCTYPE,
                    "sales_document": doc.name,
                    "counterparty": doc.get("counterparty"),
                    "contract": doc.get("contract"),
                    "customer_order": None,
                    "item": item,
                    "item_variant": variant,
                    "batch": None if item != row.item else row.get("batch") or None,
                    "warehouse": doc.get("warehouse"),
                    "department": None,
                    "responsible": responsible,
                    "business_line": doc.get("business_line"),
                    "currency": doc.get("currency"),
                    "qty": -float(qty),
                    "amount": -float(line_amount),
                    "vat_amount": -float(line_vat),
                    "amount_currency": -float(line_total),
                    "discount_amount": 0,
                    "cost": 0,
                    "direction": "receipt",
                    "line_no": no,
                }
            )
    return rows


# ---------------------------------------------------------------- money


def pos_cash_rows(doc) -> list[dict]:
    amount = _paid(doc, "cash")
    if amount <= 0:
        return []
    return [
        {
            "organization": doc.get("organization"),
            "pos_register": doc.get("pos_register"),
            "currency": doc.get("currency"),
            "shift": doc.get("shift"),
            "amount": -_money(amount),
            "movement_kind": "return",
            "direction": "expense",
            "line_no": 1,
        }
    ]


def acquiring_rows(doc) -> list[dict]:
    amount = _paid(doc, "card")
    if amount <= 0:
        return []
    return [
        {
            "organization": doc.get("organization"),
            "acquiring_terminal": frappe.db.get_value(RECEIPT_DOCTYPE, doc.get("receipt"), "acquiring_contract")
            if doc.get("receipt")
            else None,
            "currency": doc.get("currency"),
            "settlement_document_type": DOCTYPE,
            "settlement_document": doc.name,
            "amount_currency": -_money(amount),
            "amount": -_money(amount),
            "direction": "expense",
            "line_no": 1,
        }
    ]


# ---------------------------------------------------------------- the book of income and expenses


def book_rows(doc) -> list[dict]:
    kind = tax_adapter.book_kind(doc.get("organization"), doc.get("posting_date"))
    if not kind:
        return []
    base = {
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "vat_amount": 0,
        "entry_date": doc.get("posting_date"),
        "direction": "receipt",
    }
    rows = []
    paid = _paid(doc, "cash") + _paid(doc, "card")
    if paid > 0:
        revenue = frappe.db.get_value("Income Expense Item", {"predefined_id": REVENUE_ITEM})
        rows.append({**base, "entry_kind": "income", "item": revenue, "amount": -_money(paid), "line_no": 1})
    if kind == "fop_general":
        cost = sum((_dec(r["amount"]) for r in stock_rows(doc)), Decimal(0))
        if cost > 0:
            item = frappe.db.get_value("Income Expense Item", {"predefined_id": COST_ITEM})
            rows.append({**base, "entry_kind": "expense", "item": item, "amount": -_money(cost), "line_no": 2})
    return rows


def collect(doc) -> dict[str, list[dict]]:
    """Rows of every register; empty unless the return is fiscalized (or waits for sending)."""
    if not posting_stock.applies(doc):
        return {}
    result = {
        STOCK: stock_rows(doc),
        IN_WAREHOUSES: in_warehouses_rows(doc),
        SERIAL_STOCK: serial_rows(doc),
        SALES: sales_rows(doc),
        POS_CASH: pos_cash_rows(doc),
        ACQUIRING: acquiring_rows(doc),
        BOOK: book_rows(doc),
    }
    # УП-РП-1…3: the storno of the revenue, the VAT and the cost of the receipt
    from beeone_app.finance.management_postings import retail_entries, retail_income_expense

    result["Management Entry"] = retail_entries(doc, result)
    result["Income Expense"] = retail_income_expense(doc, result["Management Entry"])
    return result


def check_balances(doc, movements: dict) -> None:
    """The balance of the POS register must not become negative by the cash refund."""
    from beeone_app.retail import balances

    balances.check_pos_cash(doc, movements.get(POS_CASH), message=NOT_ENOUGH_CASH)
