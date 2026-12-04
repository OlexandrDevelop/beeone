# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Counterparty Access Group catalog."""

import frappe
from frappe import _

from beeone_app.core.catalog import HiveFirmCatalog


def access_group_usage(group):
    """Number of places that use the access group (for now: counterparties only).

    The usage in user access groups (administration) is to be added here by the administration task.
    """
    return frappe.db.count("Counterparty", {"access_group": group})


class CounterpartyAccessGroup(HiveFirmCatalog):
    """Flat catalog of labels used to group counterparties for access."""

    def validate(self):
        super().validate()
        self._check_name_filled()
        self._check_name_unique()
        self._warn_if_marked_while_used()

    def on_trash(self):
        if access_group_usage(self.name):
            frappe.throw(_("Група доступу „{0}“ використовується — видалення неможливе").format(self.access_group_name or self.name))

    def _check_name_filled(self):
        self.access_group_name = (self.access_group_name or "").strip()
        if not self.access_group_name:
            frappe.throw(_("Не заповнено поле „Найменування“"))

    def _check_name_unique(self):
        if self.deletion_mark:
            return
        # case-insensitive comparison, elements marked for deletion are ignored
        duplicate = frappe.db.sql(
            """select name from `tabCounterparty Access Group`
            where lower(access_group_name) = lower(%s) and coalesce(deletion_mark, 0) = 0 and name != %s limit 1""",
            (self.access_group_name, self.name or ""),
        )
        if duplicate:
            frappe.throw(_("Група доступу контрагентів „{0}“ уже існує").format(self.access_group_name))

    def _warn_if_marked_while_used(self):
        if not self.deletion_mark or self.is_new():
            return
        if frappe.db.get_value(self.doctype, self.name, "deletion_mark"):
            return
        used = access_group_usage(self.name)
        if used:
            frappe.msgprint(_("Група доступу використовується в {0} контрагентах").format(used), alert=False)
