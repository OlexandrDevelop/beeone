# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class LedgerTotals(Document):
    """Monthly totals of the Ledger Entry register. Written only by the platform (frappe.beeone.accounting_totals)."""
