# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Management Account catalog controller."""

import frappe
from frappe import _
from beeone_app.core.catalog import HiveFirmCatalog


class ManagementAccount(HiveFirmCatalog):
    """Hierarchical management account catalog."""

    nsm_parent_field = "parent_account"

    def validate(self):
        super().validate()
        self._validate_code_and_parent()

    def _validate_code_and_parent(self):
        if not self.code:
            frappe.throw(_("Не заповнено поле „Код“"), title=_("Management Account"))
        if not self.title:
            frappe.throw(_("Не заповнено поле „Найменування“"), title=_("Management Account"))

        if self.parent_account and not self.is_group:
            parent_code = frappe.db.get_value("Management Account", self.parent_account, "code") if frappe.db else None
            if parent_code and not self.code.startswith(parent_code):
                frappe.throw(
                    _("Код підрахунку має починатися з {0}").format(parent_code),
                    title=_("Management Account"),
                )
