# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: movements of the registers «Продажі» and «Замовлення покупців» (PRD-069).

Source of truth: docs/продажі/видаткова-накладна.md («Рухи по регістрах»: Продажі, Замовлення покупців) and
docs/продажі/регістр-продажі.md. Only the kind `sale` writes them; `commission_transfer` and `processing_transfer` do
not. Money is written in the accounting currency (`× exchange_rate / exchange_multiplicity`), the quantity in base
units (`qty × conversion_factor`); `amount_currency` of the register «Продажі» is the row total in the document
currency. Cancelling and editing a posted document are done by the platform from the lists returned here.
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_shipment import sales_shipment_bundles as bundles
from beeone_app.sales.doctype.sales_shipment.sales_shipment_items_form import SALE, TABLE
from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import movements
from beeone_app.sales.doctype.sales_shipment.sales_shipment_stock_movements import DOCTYPE, _base_qty, _is_own, _money

SALES = "Sales Register"
ORDERS = "Customer Orders Register"
# «Управлінський»: the entries of the revenue, the VAT and the cost of the shipment (management_movements below)
MANAGEMENT_ENTRY = "Management Entry"
MOVEMENT_REGISTERS = [SALES, ORDERS, MANAGEMENT_ENTRY]


def ensure_sales_registers():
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


def is_sale(doc) -> bool:
    return (doc.get("operation_kind") or SALE) == SALE


def accounting_factor(doc) -> Decimal:
    """Rate of the document to the accounting currency: `exchange_rate / exchange_multiplicity`."""
    return pricing._dec(doc.get("exchange_rate") or 1) / pricing._dec(doc.get("exchange_multiplicity") or 1)


def amount_without_vat(doc, row) -> Decimal:
    """`amount`; with «ціна включає ПДВ» the VAT is inside it: `amount − vat_amount`."""
    amount = pricing._dec(row.get("amount"))
    if doc.get("amount_includes_vat"):
        amount -= pricing._dec(row.get("vat_amount"))
    return amount


def _rows(doc):
    """[(row number, row)] of the rows of «Запаси» with an item."""
    return [(no, row) for no, row in enumerate(doc.get(TABLE) or [], start=1) if row.get("item")]


@movements(SALES)
def sales_movements(doc):
    """Turnover of the own rows: one record per row with its cost (the expense of «Запаси», FIFO of the batches as in 1С;
    user 2026-11-23); the closing of the month writes only the correction."""
    if not is_sale(doc):
        return []
    from beeone_app.sales.doctype.sales_shipment.sales_shipment_stock_movements import line_costs

    factor = accounting_factor(doc)
    costs = line_costs(doc)
    rows = []
    for no, source in _rows(doc):
        if not _is_own(source):
            continue
        # a set is written by its components: the amounts of the row are split between them (NOM-06)
        parts = bundles.components(source)
        if len(parts) == 1 and parts[0] is source:
            shares = None
        else:
            shares = {
                field: bundles.split(doc, source, value, parts)
                for field, value in (
                    ("amount", amount_without_vat(doc, source)),
                    ("vat_amount", source.get("vat_amount")),
                    ("total", source.get("total")),
                    ("discount_amount", source.get("discount_amount")),
                )
            }
        for position, row in enumerate(parts):
            if shares is None:
                amount, vat_amount = amount_without_vat(doc, row), pricing._dec(row.get("vat_amount"))
                total, discount = pricing._dec(row.get("total")), pricing._dec(row.get("discount_amount"))
            else:
                amount, vat_amount = shares["amount"][position], shares["vat_amount"][position]
                total, discount = shares["total"][position], shares["discount_amount"][position]
            rows.append(
                {
                    "organization": doc.get("organization"),
                    "sales_document_type": DOCTYPE,
                    "sales_document": doc.name,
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
                    "discount_card": doc.get("discount_card"),
                    "currency": doc.get("currency"),
                    "qty": float(_base_qty(row)),
                    "amount": _money(amount * factor),
                    "vat_amount": _money(vat_amount * factor),
                    "amount_currency": _money(total),
                    "discount_amount": _money(discount * factor),
                    "cost": _money(costs.get((no, row.item, row.get("item_variant") or None), Decimal(0))),
                    "direction": "receipt",
                    "line_no": no,
                }
            )
    return rows


@movements(ORDERS)
def orders_movements(doc):
    """Expense of the ordered quantity for every row under an order (own and consigned rows alike)."""
    if not is_sale(doc):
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
                "qty": -float(qty),
                "shipment_date": dates[order],
                "direction": "expense",
                "line_no": no,
            }
        )
    return rows


@movements(MANAGEMENT_ENTRY)
def management_movements(doc):
    """УП-ВН-1 Дт 30.1 Кт 60 (net revenue), УП-ВН-2 Дт 30.1 Кт 34 (VAT) (docs/фінанси/регістр-управлінський.md:204)."""
    if not is_sale(doc):
        return []
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

    chart = _chart()
    factor = float(accounting_factor(doc))
    contract = doc.get("contract")
    contract_mode = frappe.db.get_value("Counterparty Contract", contract, "settlement_mode") if contract else None
    by_doc = (contract_mode == "by_documents")
    doc_pair = ("Sales Shipment", doc.name) if by_doc else None
    customer_values = (doc.get("counterparty"), contract, doc_pair)

    entries = []
    total_rev = Decimal(0)
    for no, row in _rows(doc):
        if not _is_own(row):
            continue
        total_rev += amount_without_vat(doc, row)

    revenue = round(float(total_rev) * factor, 2)
    if revenue:
        income_item = frappe.db.get_value("Income Expense Item", {"predefined_id": "sales_revenue"}, "name")
        credit_values = (income_item, doc.get("business_line"))
        entries.append(
            _entry(
                doc, chart, "30.1", "60", revenue, "УП-ВН-1 Виручка від реалізації",
                debit_values=customer_values, credit_values=credit_values,
            )
        )

    # УП-ЗМ-1 Дт 70 Кт 20.1: the cost of sales at posting (the closing of the month writes only the correction)
    from beeone_app.finance.month_closing import entry as closing_entry, predefined_item
    from beeone_app.finance.month_closing.business_line import line_of
    from beeone_app.sales.doctype.sales_shipment.sales_shipment_stock_movements import stock_movements as _stock

    cost_item = predefined_item("cost_of_goods")
    line = line_of({"business_line": doc.get("business_line")})
    for stock_row in _stock(doc):
        cost_entry = closing_entry(
            "УП-ЗМ-1", "Собівартість реалізації", doc.get("organization"), "70", "20.1", -Decimal(str(stock_row["amount"])),
            (cost_item, line, doc.get("department")), (stock_row.get("warehouse"), stock_row["item"], stock_row.get("batch")),
        )
        if cost_entry:
            entries.append(cost_entry)

    vat_total = sum((pricing._dec(r.get("vat_amount")) for no, r in _rows(doc) if _is_own(r)), Decimal(0))
    vat = round(float(vat_total) * factor, 2)
    if vat:
        entries.append(
            _entry(
                doc, chart, "30.1", "34", vat, "УП-ВН-2 ПДВ від реалізації",
                debit_values=customer_values,
            )
        )
    return entries
