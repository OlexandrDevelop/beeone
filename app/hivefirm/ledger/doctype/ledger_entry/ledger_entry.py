# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class LedgerEntry(Document):
    """A posting of the regulated ledger. Written only by the RecordSet of a registrar document."""
