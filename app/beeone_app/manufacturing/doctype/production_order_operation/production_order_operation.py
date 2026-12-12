# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class ProductionOrderOperation(Document):
    """Child table row «Операції» (T-2844): amount = qty × norm_hours × rate, see manufacturing/operations.py."""
