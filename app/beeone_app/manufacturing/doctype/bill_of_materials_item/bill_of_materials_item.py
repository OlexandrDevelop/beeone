# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Child table «Матеріали» of Bill of Materials (VYR-002)."""

from frappe.model.document import Document


class BillOfMaterialsItem(Document):
    """Material row of a bill of materials."""


BillofMaterialsItem = BillOfMaterialsItem
