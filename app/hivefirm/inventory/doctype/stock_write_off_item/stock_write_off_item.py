# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class StockWriteOffItem(Document):
    """Child table row of Stock Write-off (SKL-036): structure only."""


# Frappe looks the controller up without hyphens: «Stock Write-off Item» -> StockWriteoffItem
StockWriteoffItem = StockWriteOffItem
