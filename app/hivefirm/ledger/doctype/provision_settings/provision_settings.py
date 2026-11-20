# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Provision Settings (BUH-215): the reserve and provision parameters of an organization.

Single source of truth: docs/бухоблік/налаштування-резервів.md.
One record per organization (name = organization), no code; link presentation «Резерви: {організація}».
Field behaviour: BUH-216; checks and forms: BUH-217.
"""

import frappe
from frappe import _
from frappe.utils import nowdate

from hivefirm.core.catalog import HiveFirmCatalog

DOCTYPE = "Provision Settings"
TITLE_PREFIX = "Резерви: "

# typical debt classes of a new element (docs «ТЧ Класи боргів»): days_from, days_to, percent
DEFAULT_CLASSES = (
    (0, 30, 0),
    (31, 90, 20),
    (91, 180, 50),
    (181, 365, 80),
    (366, None, 100),
)

# conditionally required fields (docs «Поля», column «Обов'язкове»): the condition and the fields it requires
VACATION_FIELDS = ("planned_vacation_pay_year", "planned_wage_fund_year", "ssc_rate", "vacation_expense_item")
WARRANTY_FIELDS = ("warranty_expense_item",)


def default_classes():
    """Rows of the typical debt classes for the `classes` table."""
    return [{"days_from": d_from, "days_to": d_to, "percent": percent} for d_from, d_to, percent in DEFAULT_CLASSES]


def bad_debt_reserve_created(organization):
    """Whether the accounting policy of the organization creates the bad debt reserve today."""
    if not organization:
        return False
    from hivefirm.company.policy import bad_debt_reserve_on_date

    return bad_debt_reserve_on_date(organization, nowdate())


def _is_empty(value):
    return value is None or value == ""


class ProvisionSettings(HiveFirmCatalog):
    def validate(self):
        super().validate()
        self.title = self._presentation()
        self._check_conditional_required()

    def _presentation(self):
        if not self.organization:
            return ""
        title = frappe.db.get_value("Organization", self.organization, "title") or self.organization
        return f"{TITLE_PREFIX}{title}"

    def _required_now(self):
        fields = []
        if self.organization and bad_debt_reserve_created(self.organization):
            fields.append("doubtful_method")
        if self.doubtful_method == "coefficient":
            fields.append("doubtful_coefficient")
        if self.vacation_reserve:
            fields.extend(VACATION_FIELDS)
        if self.warranty_provision:
            fields.extend(WARRANTY_FIELDS)
        return fields

    def _check_conditional_required(self):
        missing = [f for f in self._required_now() if _is_empty(self.get(f))]
        if not missing:
            return
        labels = ", ".join(_(self.meta.get_label(f), context=self.doctype) for f in missing)
        frappe.throw(
            _("Error: Value missing for {0}: {1}").format(_(self.doctype), labels),
            frappe.MandatoryError,
            title=_("Missing Fields"),
        )
