# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The effect of the waybills on the customer order and the return from the customer on the basis of a waybill
(docs/доставка/експрес-накладна.md, «Вплив на замовлення покупця»)."""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.delivery import constants as k

NONE, CREATED, IN_TRANSIT, ARRIVED, RECEIVED, REFUSED, RETURNED = "no_waybill", "created", "in_transit", "arrived", "received", "refused", "returned"
ORDER_STEP = {k.DRAFT: 0, k.CREATED: 0, k.IN_TRANSIT: 1, k.ARRIVED: 2, k.RECEIVED: 3, k.RETURNED: 3}
STATE_BY_STEP = {0: CREATED, 1: IN_TRANSIT, 2: ARRIVED, 3: RECEIVED}
MSG_RETURN_DONE = "За цією ЕН повернення вже створено {0}"
MSG_NO_SHIPMENT = "За замовленням немає відвантаження, за яким можна створити повернення"


def delivery_state(states):
    """The «Стан доставки» of an order by the states of its waybills; cancelled ones are not counted."""
    active = [s for s in states if s != k.CANCELLED]
    if not active:
        return NONE
    if k.REFUSED in active:
        return REFUSED
    if all(s == k.RETURNED for s in active):
        return RETURNED
    if all(s == k.RECEIVED for s in active):
        return RECEIVED
    step = min(ORDER_STEP[s] for s in active)
    return STATE_BY_STEP[step]


def refresh(order):
    if not order or not frappe.db.has_column(k.ORDER, "delivery_state"):
        return NONE
    states = frappe.get_all(k.WAYBILL, filters={"customer_order": order, "docstatus": ["<", 2]}, pluck="state")
    value = delivery_state(states)
    if frappe.db.get_value(k.ORDER, order, "delivery_state") != value:
        frappe.db.set_value(k.ORDER, order, "delivery_state", value, update_modified=False)
    return value


def refresh_for_waybill(doc, previous_state=None):
    """The state of the order after a change of a waybill; a refusal is written to the stream of the order."""
    if not doc.customer_order:
        return
    refresh(doc.customer_order)
    if doc.state == k.REFUSED and previous_state != k.REFUSED:
        try:
            frappe.get_doc(k.ORDER, doc.customer_order).add_comment("Info", _("ЕН {0}: відмова одержувача").format(doc.number))
        except Exception:
            frappe.log_error(title="Delivery: the comment of the order")


def _shipment_of(doc):
    if doc.sales_shipment:
        return doc.sales_shipment
    return frappe.db.get_value(
        k.SHIPMENT, {"customer_order": doc.customer_order, "docstatus": 1, "operation_kind": "sale"}, "name", order_by="posting_date, creation"
    ) if doc.customer_order else None


def create_customer_return(name):
    """«Створити повернення від покупця»: a draft on the basis of the shipment, the rows are those of the waybill."""
    doc = frappe.get_doc(k.WAYBILL, name) if isinstance(name, str) else name
    if doc.customer_return:
        return {"ok": False, "message": _(MSG_RETURN_DONE).format(doc.customer_return)}
    if doc.state not in (k.REFUSED, k.RETURNED):
        return {"ok": False, "message": _("Повернення від покупця доступне для ЕН у станах „Відмова“ і „Повернення“")}
    shipment = _shipment_of(doc)
    if not shipment:
        return {"ok": False, "message": _(MSG_NO_SHIPMENT)}
    from beeone_app.sales.doctype.sales_shipment.sales_shipment_basis_out import make_customer_return

    ret = make_customer_return(shipment)
    wanted = {}
    for row in doc.items:
        wanted[row.item] = wanted.get(row.item, 0) + flt(row.qty)
    keep = []
    for row in ret.get("inventory") or []:
        qty = wanted.get(row.item)
        if not qty:
            continue
        take = min(flt(row.qty), qty)
        wanted[row.item] = qty - take
        row.qty = take
        keep.append(row)
    if keep:
        ret.set("inventory", keep)
    ret.insert(ignore_permissions=True)
    frappe.db.set_value(k.WAYBILL, doc.name, "customer_return", ret.name, update_modified=False)
    return {"ok": True, "message": ret.name, "customer_return": ret.name}
