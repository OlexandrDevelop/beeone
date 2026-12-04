# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: a customer order put into the header proposes to fill the document (PRD-047).

Source of truth: docs/продажі/рахунок-на-оплату.md (field «Замовлення покупця», A5).
"""

from beeone_app.core.forms import confirm, on_change
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_basis import fill_from_order

DOCTYPE = "Sales Invoice for Payment"


@on_change(DOCTYPE, "customer_order")
def on_change_customer_order(doc, row=None):
    order = pricing._get(doc, "customer_order")
    if not order or pricing._get(doc, pricing.TABLE, []):
        return
    confirm("Заповнити документ за замовленням?")
    fill_from_order(doc, order)
