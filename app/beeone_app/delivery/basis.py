# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Створити на основі»: express waybill on a shipment or an order, return from the customer on a waybill (BASIS of the module Sales)."""

import frappe
from frappe import _

from beeone_app.company.settings import is_enabled
from beeone_app.delivery import constants as k
from beeone_app.delivery import waybill as service


def _check_option():
    if not is_enabled(k.OPTION):
        frappe.throw(_("Доставка вимкнена"))


@frappe.whitelist()
def make_waybill_from_shipment(source_name):
    _check_option()
    return service.build_from_base(k.SHIPMENT, source_name)


@frappe.whitelist()
def make_waybill_from_order(source_name):
    _check_option()
    return service.build_from_base(k.ORDER, source_name)


@frappe.whitelist()
def make_customer_return_from_waybill(source_name):
    """A draft of the return on the shipment of the waybill, the rows are those of the waybill; it is saved by the command so that
    the waybill keeps the link (docs: the document is not created automatically, the person decides)."""
    from beeone_app.delivery import orders

    result = orders.create_customer_return(source_name)
    if not result["ok"]:
        frappe.throw(result["message"])
    return frappe.get_doc("Customer Return", result["customer_return"])
