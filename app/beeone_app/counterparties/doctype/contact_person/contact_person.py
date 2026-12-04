# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Contact Person catalog."""

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.counterparties import usage
from beeone_app.counterparties.contact_info import delete_contact_info, save_owner_contact_info


class ContactPerson(HiveFirmCatalog):
    """Flat catalog of contact persons owned by a counterparty."""

    def validate_higher_perm_levels(self):
        # Runs before validate(), while the submitted value is still present:
        # the base implementation would silently reset it.
        self._check_deletion_mark_permission()
        super().validate_higher_perm_levels()

    def validate(self):
        super().validate()
        self._check_required()
        self._check_counterparty_is_item()
        self._check_birth_date()
        self._check_owner_change()
        self._warn_duplicate_name()
        self._check_main_and_mark()

    def _check_required(self):
        self.contact_name = (self.contact_name or "").strip()
        for field, label in (("contact_name", "ПІБ"), ("counterparty", "Контрагент")):
            if not self.get(field):
                frappe.throw(_("Не заповнено поле „{0}“").format(label), frappe.MandatoryError)

    def _check_counterparty_is_item(self):
        if frappe.db.get_value("Counterparty", self.counterparty, "is_group"):
            frappe.throw(_("„{0}“ — група контрагентів, вибрати можна лише елемент").format(self.counterparty))

    def _check_birth_date(self):
        if self.birth_date and getdate(self.birth_date) > getdate(nowdate()):
            frappe.throw(_("Дата народження не може бути в майбутньому"))

    def _check_owner_change(self):
        """After the first save the owner is locked when the person is chosen in documents."""
        if self.is_new():
            return
        before = frappe.db.get_value(self.doctype, self.name, "counterparty")
        if before and before != self.counterparty and usage.person_has_documents(self.name):
            frappe.throw(_("Контактна особа використовується в документах — змінити контрагента неможливо"))

    def _warn_duplicate_name(self):
        """The same name (any case) of another live person of the counterparty: a warning only."""
        if self.deletion_mark:
            return
        filters = {"counterparty": self.counterparty, "deletion_mark": 0, "name": ("!=", self.name)}
        for name, existing in frappe.get_all(self.doctype, filters=filters, fields=["name", "contact_name"], as_list=True):
            if (existing or "").strip().lower() == self.contact_name.lower():
                frappe.msgprint(
                    _("Контактна особа „{0}“ цього контрагента вже існує").format(self.contact_name),
                    indicator="orange",
                )
                return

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
        used = usage.person_usage(self.name, limit=1)
        if used:
            frappe.throw(
                _("Контактна особа „{0}“ використовується в „{1}“ — видалення неможливе").format(
                    self.contact_name or self.name, used[0][0]
                ),
                frappe.LinkExistsError,
            )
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
