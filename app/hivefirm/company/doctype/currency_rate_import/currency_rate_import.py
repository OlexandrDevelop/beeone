# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Currency Rate Import: parameters of the rates download from NBU (KOM-019); the algorithm is KOM-053."""

import frappe
from frappe import _
from frappe.model.document import Document

from hivefirm.company.settings import ADMIN_ROLE

RUN_ROLES = (ADMIN_ROLE, "Бухгалтер")


def check_run_permission():
    """Only the administrator and the accountant start the download by hand."""
    if frappe.session.user == "Administrator" or set(RUN_ROLES) & set(frappe.get_roles()):
        return
    frappe.throw(_("Недостатньо прав для завантаження курсів валют"), frappe.PermissionError)


class CurrencyRateImport(Document):
    @frappe.whitelist()
    def run(self):
        check_run_permission()
