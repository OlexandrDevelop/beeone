# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Patch (post model sync): the delivery section on an existing populated site (T-2788).

The new columns `Customer Order.delivery_state` and `Sales Shipment.no_delivery` are added by the Custom Fields; the rows that
exist keep every value and get the defaults («Немає ЕН», «не виключено зі списку «До відправки»»). The predefined service,
the role and the registers are made by the same idempotent functions the migration runs. Running it twice changes nothing.
"""

import frappe


def execute():
    from beeone_app.delivery import install, settlement

    install.execute()
    if frappe.db.exists("DocType", "Register"):
        settlement.ensure_register()
        settlement.ensure_movement_registers()
