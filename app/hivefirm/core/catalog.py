# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""HiveFirmCatalog: base document class for catalogs.

Enforces:
- Protection of predefined catalog elements: cannot set deletion_mark, cannot change predefined_field value.
- deletion_mark support on catalogs.
"""

import frappe
from frappe import _
from frappe.model.document import Document


class HiveFirmCatalog(Document):
    """Base class for HiveFirm catalog doctypes."""

    def validate(self):
        if hasattr(super(), "validate"):
            super().validate()
        self._check_predefined_protection()

    def _check_predefined_protection(self):
        if not getattr(self, "doctype", None) or not getattr(self, "name", None):
            return

        from frappe.beeone import catalog_meta

        catalog = catalog_meta.get_catalog(self.doctype)
        predefined_field = getattr(catalog, "predefined_field", None) if catalog else None

        if not predefined_field:
            return

        # Check if current document is or was predefined
        is_current_predefined = bool(predefined_field and self.get(predefined_field))
        was_predefined = False

        if not self.is_new():
            db_doc = frappe.db.get_value(
                self.doctype,
                self.name,
                [predefined_field],
                as_dict=True,
            )
            if db_doc:
                if predefined_field and db_doc.get(predefined_field):
                    was_predefined = True
                    # Disallow changing predefined field
                    if self.get(predefined_field) != db_doc.get(predefined_field):
                        frappe.throw(
                            _("Cannot change predefined ID of predefined element"),
                            title=_("Predefined Element"),
                        )

        if (is_current_predefined or was_predefined) and (self.get("deletion_mark") or self.get("disabled")):
            frappe.throw(
                _("Предвизначений елемент не можна позначити на видалення"),
                title=_("Predefined Element"),
            )
