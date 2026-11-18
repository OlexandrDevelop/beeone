# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Contact Person catalog."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.counterparties.contact_info import delete_contact_info, save_owner_contact_info


class ContactPerson(HiveFirmCatalog):
    """Flat catalog of contact persons owned by a counterparty."""

    def validate_higher_perm_levels(self):
        # Runs before validate(), while the submitted value is still present:
        # the base implementation would silently reset it.
        self._check_deletion_mark_permission()
        super().validate_higher_perm_levels()

    def validate(self):
        super().validate()
        self._check_main_and_mark()

    def _check_main_and_mark(self):
        """A marked person cannot become main; marking the main person clears the flag."""
        if not (self.is_main and self.deletion_mark):
            return
        was_main = not self.is_new() and frappe.db.get_value(self.doctype, self.name, "is_main")
        was_marked = not self.is_new() and frappe.db.get_value(self.doctype, self.name, "deletion_mark")
        if was_main and not was_marked:
            self.is_main = 0  # no replacement is assigned automatically
        else:
            frappe.throw(_("Контактна особа позначена на видалення"))

    def on_update(self):
        """Write the contact info set; setting is_main resets the others of the counterparty."""
        save_owner_contact_info(self, "contact_person")
        if not self.is_main or self.deletion_mark:
            return
        others = frappe.get_all(
            self.doctype,
            filters={"counterparty": self.counterparty, "is_main": 1, "name": ("!=", self.name)},
            pluck="name",
        )
        for other in others:
            frappe.db.set_value(self.doctype, other, "is_main", 0)
        if others:
            frappe.msgprint(
                _("Основною контактною особою контрагента тепер є „{0}“").format(self.contact_name)
            )

    def on_trash(self):
        delete_contact_info("contact_person", self.name)

    def _check_deletion_mark_permission(self):
        """Only roles with permlevel-1 write access may change deletion_mark."""
        if self.flags.ignore_permissions or frappe.session.user == "Administrator":
            return
        before = 0 if self.is_new() else int(
            frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0
        )
        if int(self.deletion_mark or 0) == before:
            return
        if 1 not in self.meta.get_permlevel_access("write"):
            frappe.throw(
                _("No permission to set the deletion mark of a contact person"),
                frappe.PermissionError,
            )
