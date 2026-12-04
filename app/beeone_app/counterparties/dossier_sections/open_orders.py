"""Dossier section «Незавершені замовлення» (KNT-059): orders with an unfulfilled quantity on `date_to`.

Sources: Customer Orders Register and Supplier Orders Register (signed quantities, balance = sum up to `date_to`)
and the posted order documents. An open line is an item (with variant) of the order whose register balance is > 0.
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe.utils import getdate

from beeone_app.counterparties import dossier
from beeone_app.counterparties.dossier_sections._common import column, title

SECTION_ID = "open_orders"
ZERO = Decimal(0)

# (label of the type, order doctype, register, register link field, state doctype, date field of the register)
KINDS = (
    ("Замовлення покупця", "Customer Order", "Customer Orders Register", "customer_order", "Customer Order State", "shipment_date"),
    ("Замовлення постачальнику", "Supplier Order", "Supplier Orders Register", "supplier_order", "Supplier Order State", "expected_date"),
)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value) -> float:
    return float(round(value, 2))


def _open_lines(register, link, organization, date_to):
    """{order: number of items with a positive balance on `date_to`}; {order: earliest date of those lines}."""
    conditions = [[register, "posting_date", "<=", date_to], [register, link, "is", "set"]]
    if organization:
        conditions.append([register, "organization", "=", organization])
    rows = frappe.get_list(
        register,
        filters=conditions,
        fields=[link, "item", "item_variant", {"SUM": "qty", "as": "balance"}],
        group_by=f"{link}, item, item_variant",
        limit_page_length=0,
    )
    counts = defaultdict(int)
    for row in rows:
        if _d(row.get("balance")) > 0:
            counts[row.get(link)] += 1
    return counts


def _dates(register, link, date_field, orders, date_to):
    """{order: earliest date of the register rows with a positive date (the date of the order lines)}"""
    if not orders:
        return {}
    rows = frappe.get_list(
        register,
        filters=[[register, link, "in", list(orders)], [register, "posting_date", "<=", date_to], [register, date_field, "is", "set"]],
        fields=[link, {"MIN": date_field, "as": "first_date"}],
        group_by=link,
        limit_page_length=0,
    )
    return {row.get(link): row.get("first_date") for row in rows}


def _rows(filters, date_to, kind):
    label, doctype, register, link, state_doctype, date_field = kind
    counts = _open_lines(register, link, filters.get("organization"), date_to)
    if not counts:
        return []
    conditions = {"name": ["in", list(counts)], "docstatus": 1, "counterparty": filters.get("counterparty")}
    for field in ("organization", "contract"):
        if filters.get(field):
            conditions[field] = filters[field]
    fields = ["name", "posting_date", "order_state", "contract", "document_amount"]
    if doctype == "Customer Order":
        fields.append("shipment_date")
    orders = frappe.get_list(doctype, filters=conditions, fields=fields, limit_page_length=0)
    if doctype == "Customer Order":
        shipment = {o.name: o.shipment_date for o in orders}
    else:
        shipment = _dates(register, link, date_field, [o.name for o in orders], date_to)
    colors = {s.name: s.color for s in frappe.get_all(state_doctype, fields=["name", "color"])}

    rows = []
    for order in sorted(orders, key=lambda o: (getdate(o.posting_date), o.name)):
        due = shipment.get(order.name)
        overdue = bool(due) and getdate(due) < date_to
        rows.append(
            {
                "o_type": label,
                "o_doc": order.name,
                "o_date": order.posting_date,
                "o_state": order.order_state,
                "o_state_title": title(state_doctype, order.order_state),
                "o_state_color": colors.get(order.order_state),
                "o_contract": order.contract,
                "o_contract_title": title("Counterparty Contract", order.contract),
                "o_amount": _money(_d(order.document_amount)),
                "o_open_lines": counts[order.name],
                "o_shipment_date": due,
                "style": "red" if overdue else "",
            }
        )
    return rows


def build(filters):
    date_to = getdate(filters.get("date_to")) if filters.get("date_to") else getdate()
    rows = []
    for kind in KINDS:  # customer orders first, then supplier orders; each by date ascending
        rows.extend(_rows(filters, date_to, kind))

    totals = {}
    if rows:
        dates = [getdate(r["o_shipment_date"]) for r in rows if r["o_shipment_date"]]
        totals = {
            "o_amount": _money(sum((_d(r["o_amount"]) for r in rows), ZERO)),
            "o_open_lines": sum(r["o_open_lines"] for r in rows),
            "o_shipment_date": min(dates) if dates else None,
        }
        if dates and min(dates) < date_to:
            totals["style"] = "red"

    return {
        "id": SECTION_ID,
        "title": dossier.SECTION_TITLES[SECTION_ID],
        "columns": [
            column("o_doc", "Документ", "Link"),
            column("o_date", "Дата", "Date"),
            column("o_state", "Стан"),
            column("o_contract", "Договір", "Link"),
            column("o_amount", "Сума", "Currency", total="sum"),
            column("o_open_lines", "Невиконаних позицій", "Int", total="sum"),
            column("o_shipment_date", "Дата відвантаження", "Date", total="min"),
        ],
        "rows": rows,
        "totals": totals,
        "group_by": "o_type",
    }


dossier.SECTION_BUILDERS[SECTION_ID] = build
