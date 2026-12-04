# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Bank Exchange page: the form of Bank Exchange Run (GRO-009). Available only when the option `use_bank_exchange` is on."""

import frappe
from frappe import _

PAGE = "bank_exchange"
OPTION = "use_bank_exchange"
RUN = "Bank Exchange Run"


def check_access(user=None):
    """Raise PermissionError when the page is hidden by the option or the user has no right to the run."""
    from beeone_app.company.settings import is_enabled

    if not is_enabled(OPTION):
        frappe.throw(_("Обмін з банком вимкнено в налаштуваннях обліку"), exc=frappe.PermissionError)
    if not frappe.has_permission(RUN, "create", user=user or frappe.session.user):
        frappe.throw(_("Немає прав на обмін з банком"), exc=frappe.PermissionError)


def has_permission(doc, ptype=None, user=None, **kwargs):
    """has_permission hook of the Page doctype: only the Bank Exchange page depends on the option."""
    if doc.get("name") != PAGE:
        return True
    from beeone_app.company.settings import is_enabled

    return is_enabled(OPTION)


@frappe.whitelist()
def get_run_doctype():
    check_access()
    return RUN
