# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The services of the invoices for payment move from «Товари» to «Послуги» (T-2760).
Source of truth: docs/продажі/рахунок-на-оплату.md («Табличні частини», «Товари» і «Послуги»).

«Послуги» (`services`) are rows of the same DocType Sales Invoice for Payment Item as «Товари» (`inventory`), so a row
is moved by its `parentfield` only: the row keeps its name, every column (also the custom ones of a client) and its
amounts. A row of «Товари» whose item is a service or a work goes to the end of «Послуги» in its invoice; both tables
are numbered again from 1. The totals of the documents do not change (the same rows); the movements are not rewritten
(the register «Рахунки на оплату» takes the amount of the header). The `modified` of the documents is not touched.
A repeated run changes nothing: no service is left in «Товари».
"""

import frappe

INVOICE = "Sales Invoice for Payment"
GOODS, SERVICES = "inventory", "services"
SERVICE_ITEM_TYPES = ("service", "work")


def _invoices() -> list[str]:
    """Invoices with a service or a work in «Товари»."""
    return [
        name
        for (name,) in frappe.db.sql(
            """SELECT DISTINCT r."parent" FROM "tabSales Invoice for Payment Item" r
            JOIN "tabItem" i ON i."name" = r."item"
            WHERE r."parenttype" = %s AND r."parentfield" = %s AND i."item_type" IN %s
            ORDER BY 1""",
            (INVOICE, GOODS, SERVICE_ITEM_TYPES),
        )
    ]


def move_services(invoice: str) -> int:
    """Move the services of one invoice to «Послуги»; returns the number of the moved rows."""
    rows = frappe.db.sql(
        """SELECT r."name", r."parentfield", r."idx", i."item_type" FROM "tabSales Invoice for Payment Item" r
        LEFT JOIN "tabItem" i ON i."name" = r."item"
        WHERE r."parent" = %s AND r."parenttype" = %s AND r."parentfield" IN (%s, %s)
        ORDER BY r."idx", r."name" ASC""",
        (invoice, INVOICE, GOODS, SERVICES),
        as_dict=True,
    )
    goods = [row for row in rows if row.parentfield == GOODS and row.item_type not in SERVICE_ITEM_TYPES]
    moved = [row for row in rows if row.parentfield == GOODS and row.item_type in SERVICE_ITEM_TYPES]
    if not moved:
        return 0
    services = [row for row in rows if row.parentfield == SERVICES] + moved
    for table, lines in ((GOODS, goods), (SERVICES, services)):
        for idx, row in enumerate(lines, start=1):
            if row.parentfield != table or int(row.idx or 0) != idx:
                frappe.db.sql(
                    'UPDATE "tabSales Invoice for Payment Item" SET "parentfield" = %s, "idx" = %s WHERE "name" = %s',
                    (table, idx, row.name),
                )
    return len(moved)


def execute():
    frappe.reload_doc("sales", "doctype", "sales_invoice_for_payment")
    moved = 0
    invoices = _invoices()
    for number, invoice in enumerate(invoices, start=1):
        moved += move_services(invoice)
        if number % 200 == 0:
            frappe.db.commit()
    frappe.db.commit()
    if invoices:
        print(f"T-2760: {moved} service rows of {len(invoices)} invoices for payment moved to «Послуги»")
