# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class ProductionOrderMaterial(Document):
    """Child table row «Матеріали» of Production Order (T-2262): the quantity and the reserve of a material."""
