# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Expense Report document, «Авансовий звіт» (GRO-016): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-180…GRO-195.

The advance holder reads only their own reports: `advance_holder` is the employee whose `Employee.user`
is the session user. Frappe has no role inheritance, so the user is restricted only when the advance holder
role is the only role that gives rights on the document.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "АЗ"
HOLDER_ROLE = "Підзвітна особа"
# the functional options the visibility of the fields depends on (read by the form through `__onload`)
FUNCTIONAL_OPTIONS = ("use_multiple_organizations", "use_multi_currency", "use_item_variants", "use_multiple_uom", "use_contracts")
# the roles that see the reports of every advance holder
WIDE_ROLES = {"Бухгалтер-обліковець", "Керівник", "System Manager"}


def _own_only(user) -> bool:
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return HOLDER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_employees(user) -> list[str]:
    return frappe.get_all("Employee", filters={"user": user}, pluck="name", ignore_permissions=True)


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_only(user):
        return True
    return bool(doc.get("advance_holder")) and doc.get("advance_holder") in _own_employees(user)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if not _own_only(user):
        return ""
    employees = _own_employees(user)
    if not employees:
        return "1=0"
    return "`tabExpense Report`.`advance_holder` in ({})".format(", ".join(frappe.db.escape(e) for e in employees))


class ExpenseReport(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def onload(self):
        """The VAT payer flag of the organization policy on the date of the report: `vat_rate` is mandatory for it."""
        vat_payer = None
        if self.organization:
            vat_payer = frappe.db.get_value(
                "Accounting Policy",
                {"organization": self.organization, "valid_from": ["<=", self.posting_date or frappe.utils.today()]},
                "vat_payer",
                order_by="valid_from desc",
            )
        self.set_onload("vat_payer", bool(vat_payer))
        for option in FUNCTIONAL_OPTIONS:
            self.set_onload(option, bool(frappe.db.get_single_value("HiveFirm Settings", option)))

    # ------------------------------------------------------------ GRO-187: checks of the saving and the posting

    def validate(self):
        from hivefirm.money.doctype.expense_report import expense_report_form as checks

        checks.check_on_save(self)

    def before_submit(self):
        from hivefirm.money.doctype.expense_report import expense_report_form as checks

        checks.check_on_submit(self)

    def before_cancel(self):
        from hivefirm.money.doctype.expense_report import expense_report_form as checks

        checks.check_period_open(self)
