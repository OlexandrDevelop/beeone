# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class SalesInvoiceForPaymentItem(Document):
    """Child table row of Sales Invoice for Payment (PRD-007): structure only."""


# Frappe looks the class up by the DocType name without spaces
SalesInvoiceforPaymentItem = SalesInvoiceForPaymentItem
