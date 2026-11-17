# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Bundle controller according to docs/номенклатура/набори.md (NOM-019)."""

import frappe
from frappe import _
from hivefirm.core.catalog import HiveFirmCatalog


class ItemBundle(HiveFirmCatalog):
    """Composition of a bundle item: one record per item of the «Набір» type."""

    def get_title(self):
        return self.bundle_item or self.name or ""

    def validate(self):
        super().validate()
        self.validate_single_composition()

    def validate_single_composition(self):
        if not self.bundle_item:
            return
        filters = {"bundle_item": self.bundle_item}
        if not self.is_new():
            filters["name"] = ("!=", self.name)
        if frappe.db.exists("Item Bundle", filters):
            frappe.throw(_("Для набору „{0}“ склад уже задано").format(self.bundle_item))
