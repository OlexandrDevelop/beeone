# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The services of the orders of sale move from «Товари» to «Послуги» (T-2755).
Source of truth: docs/продажі/замовлення-покупця.md («Табличні частини», «Товари» і «Послуги»).

«Послуги» (`services`) are rows of the same DocType Customer Order Inventory as «Товари» (`inventory`), so a row is
moved by its `parentfield` only: the row keeps its name, every column (also the custom ones of a client) and its
amounts. A row of «Товари» whose item is a service goes to the end of «Послуги» in its order; both tables are numbered
again from 1, and the detail of automatic discounts follows its rows (`inventory_row`, `service_row`).
The totals of the documents do not change (the same rows); the movements are not rewritten (the register «Замовлення
покупців» is collapsed by the item, the reserve stays in «Товари»). The `modified` of the documents is not touched.
Works orders are not changed. A repeated run changes nothing: no service is left in «Товари».
"""

import frappe

ORDER = "Customer Order"
ROWS = "Customer Order Inventory"
DETAIL = "Customer Order Auto Discount"
GOODS, SERVICES = "inventory", "services"


def _orders() -> list[str]:
    """Orders of sale with a service in «Товари»."""
    return [
        name
        for (name,) in frappe.db.sql(
            """SELECT DISTINCT r."parent" FROM "tabCustomer Order Inventory" r
            JOIN "tabItem" i ON i."name" = r."item"
            JOIN "tabCustomer Order" o ON o."name" = r."parent"
            WHERE r."parenttype" = %s AND r."parentfield" = %s AND i."item_type" = 'service'
                AND COALESCE(o."operation_kind", 'sale') != 'work_order'
            ORDER BY 1""",
            (ORDER, GOODS),
        )
    ]


def move_services(order: str) -> int:
    """Move the services of one order to «Послуги»; returns the number of the moved rows."""
    rows = frappe.db.sql(
        """SELECT r."name", r."parentfield", r."idx", i."item_type" FROM "tabCustomer Order Inventory" r
        LEFT JOIN "tabItem" i ON i."name" = r."item"
        WHERE r."parent" = %s AND r."parenttype" = %s AND r."parentfield" IN (%s, %s)
        ORDER BY r."idx", r."name" ASC""",
        (order, ORDER, GOODS, SERVICES),
        as_dict=True,
    )
    goods = [row for row in rows if row.parentfield == GOODS and row.item_type != "service"]
    moved = [row for row in rows if row.parentfield == GOODS and row.item_type == "service"]
    if not moved:
        return 0
    services = [row for row in rows if row.parentfield == SERVICES] + moved
    # the number of a row of «Товари» before the move (its place in the table) → (is service, number after the move)
    old_number = {row.name: no for no, row in enumerate((r for r in rows if r.parentfield == GOODS), start=1)}
    renumber = {}
    for table, lines in ((GOODS, goods), (SERVICES, services)):
        for idx, row in enumerate(lines, start=1):
            if row.name in old_number:
                renumber[old_number[row.name]] = (table == SERVICES, idx)
            if row.parentfield != table or int(row.idx or 0) != idx:
                frappe.db.sql(
                    'UPDATE "tabCustomer Order Inventory" SET "parentfield" = %s, "idx" = %s WHERE "name" = %s',
                    (table, idx, row.name),
                )
    for detail in frappe.get_all(
        DETAIL,
        filters={"parent": order, "parenttype": ORDER, "service_row": 0},
        fields=["name", "inventory_row"],
    ):
        target = renumber.get(int(detail.inventory_row or 0))
        if target:
            frappe.db.set_value(
                DETAIL, detail.name, {"service_row": int(target[0]), "inventory_row": target[1]}, update_modified=False
            )
    return len(moved)


def execute():
    frappe.reload_doc("sales", "doctype", "customer_order_auto_discount")
    frappe.reload_doc("sales", "doctype", "customer_order")
    moved = 0
    orders = _orders()
    for number, order in enumerate(orders, start=1):
        moved += move_services(order)
        if number % 200 == 0:
            frappe.db.commit()
    frappe.db.commit()
    if orders:
        print(f"T-2755: {moved} service rows of {len(orders)} customer orders moved to «Послуги»")
