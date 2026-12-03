# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class PayrollAccrualLedgerRow(Document):
    """Нарахування лише в бухобліку (T-2721): рядок дає проводку ЗП-6, розрахунків не змінює."""
