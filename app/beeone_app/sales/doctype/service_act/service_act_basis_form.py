# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Service Act: fill by the Customer Order (А6) and the handler of `customer_order` (PRD-097).

Source of truth: docs/продажі/акт-виконаних-робіт.md (А6, «Введення на підставі», «Поведінка полів › Замовлення
покупця», «Початок надання» / «Закінчення надання»). The rows take the unfulfilled remainder of the service and work
rows of the order from the register «Customer Orders Register» in the unit of the order row (a work order: the rows
`works`); prices, discounts and VAT come from the order and are not read again (no А1). The path «Customer Order →
Service Act» of PRD-034 calls `fill_from_order`.
"""

import frappe

from beeone_app.core.forms import confirm, on_change
from beeone_app.sales.doctype.customer_order import customer_order_basis as order_basis
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.service_act.service_act_prices_form import _setting, _user_employee

DOCTYPE = "Service Act"
TABLE = "services"
SERVICE_TYPES = ("service", "work")
HEADER = order_basis.HEADER


def _day(value):
    return str(value)[:10] if value else None


def fill_from_order(act, order):
    """А6: take the header from `order` and replace the rows of «Послуги» by its unfulfilled services and works."""
    if isinstance(order, str):
        order = order_basis._order(order)
    elif order_basis.movements.state_group(order) == "canceled":
        frappe.throw("Замовлення у стані „Скасоване“: введення на підставі недоступне")
    work_order = order.get("operation_kind") == "work_order"
    # an order of sale keeps its services in «Послуги» (T-2755); the rows of «Товари» are read as well, as before
    rows = list(order.get("works") or []) if work_order else pricing.sale_rows(order)
    found = order_basis._remainder_rows(order, rows, SERVICE_TYPES)
    if not found:
        frappe.throw(f"За замовленням „{order.name}“ немає невиконаних послуг")

    meta = frappe.get_meta(DOCTYPE)
    for field in HEADER:
        value = order.get(field)
        if value is not None and meta.has_field(field):
            act.set(field, value)
    act.customer_order = order.name
    business_line = order.get("business_line") if frappe.get_meta(order.doctype).has_field("business_line") else None
    act.business_line = business_line or _setting("default_business_line")
    act.responsible = _user_employee()
    if work_order:
        act.period_from = _day(order.get("work_start"))
        act.period_to = _day(order.get("work_end"))
    else:
        act.period_from = None
        act.period_to = None

    act.set(TABLE, [])
    for row, qty in found:
        values = {field: row.get(field) for field in order_basis.ROW_FIELDS if row.get(field) is not None}
        values.update(qty=qty, row_order=order.name)
        act.append(TABLE, values)
    for row in act.get(TABLE):
        pricing.recalc_row(act, row)
    pricing.recalc_totals(act, (TABLE,))
    return act


@on_change(DOCTYPE, "customer_order")
def on_change_customer_order(doc, row=None):
    """An empty table: offer to fill the document by the order; a filled table is not touched."""
    order = pricing._get(doc, "customer_order")
    if not order or list(pricing._get(doc, TABLE, []) or []):
        return
    confirm("Заповнити документ за замовленням?")
    fill_from_order(doc, order)
