# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Bundle controller according to docs/номенклатура/набори.md (NOM-019)."""

import frappe
from frappe import _
from beeone_app.core.catalog import HiveFirmCatalog


class ItemBundle(HiveFirmCatalog):
    """Composition of a bundle item: one record per item of the «Набір» type."""

    def get_title(self):
        return self.bundle_item or self.name or ""

    def validate(self):
        super().validate()
        self.validate_single_composition()
        self.validate_cost_shares()

    def validate_cost_shares(self):
        """docs/номенклатура/набори.md (Частка вартості): filled in one row — filled in all rows, the sum is 100."""
        shares = [row.cost_share for row in self.get("components") or []]
        # Frappe Float fields reload an omitted share as zero. All-zero shares mean the optional split is unset.
        if not any(float(share or 0) for share in shares):
            return
        if any(share in (None, "") for share in shares) or abs(sum(float(share) for share in shares) - 100) > 0.005:
            frappe.throw(_("Сума часток вартості має дорівнювати 100 %"))

    def validate_single_composition(self):
        if not self.bundle_item:
            return
        filters = {"bundle_item": self.bundle_item}
        if not self.is_new():
            filters["name"] = ("!=", self.name)
        if frappe.db.exists("Item Bundle", filters):
            frappe.throw(_("Для набору „{0}“ склад уже задано").format(self.bundle_item))
