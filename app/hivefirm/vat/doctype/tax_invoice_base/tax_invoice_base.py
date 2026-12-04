# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class TaxInvoiceBase(Document):
    """Child table row of Tax Invoice (PDV-005): the documents a summary invoice is based on."""
