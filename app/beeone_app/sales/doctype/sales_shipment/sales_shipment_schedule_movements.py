# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Shipment: the payment schedule in «Payment Calendar» (T-2779).

Source of truth: docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md (А5): the kind «Продаж» writes a plan
receipt per row of «Графік платежів» unless the customer order of the shipment has its own plan.
"""

from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import movements
from beeone_app.settlements import payment_schedule


@movements("Payment Calendar")
def payment_calendar(doc):
    return payment_schedule.calendar_movements(doc)
