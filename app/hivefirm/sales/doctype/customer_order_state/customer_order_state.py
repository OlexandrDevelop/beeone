# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer order state catalog."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog


class CustomerOrderState(HiveFirmCatalog):
	def validate(self):
		super().validate()
		self._check_deletion_mark_permission()

	def _check_deletion_mark_permission(self):
		if self.is_new():
			changed = bool(self.deletion_mark)
		else:
			old_value = frappe.db.get_value(self.doctype, self.name, "deletion_mark")
			changed = bool(self.deletion_mark) != bool(old_value)

		if changed and "Адміністратор" not in frappe.get_roles():
			frappe.throw(_("Only Адміністратор can change the deletion mark"), frappe.PermissionError)
