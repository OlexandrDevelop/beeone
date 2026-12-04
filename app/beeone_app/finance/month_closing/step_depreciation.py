# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Month closing step «Амортизація майна» (А5): the posted «Нарахування амортизації» of the month, created when absent."""

import frappe
from frappe import _
from frappe.utils import get_last_day

from beeone_app.finance.month_closing import StepResult

DOCTYPE = "Depreciation"
POSTING_TIME = "23:59:00"


def _existing(doc):
    return frappe.db.get_value(
        DOCTYPE,
        {"organization": doc.organization, "period_month": doc.period_month, "docstatus": ["!=", 2], "deletion_mark": 0},
        ["name", "docstatus"],
        as_dict=True,
    )


def run_depreciation(doc) -> StepResult:
    found = _existing(doc)
    if found and found.docstatus == 1:
        return StepResult("done", [_("Нарахування амортизації {0} проведено").format(found.name)])
    if found:
        return StepResult("failed", [_("Нарахування амортизації {0} не проведено").format(found.name)])
    from beeone_app.assets.doctype.depreciation.depreciation_form import fill_assets

    # the accrual of the month is dated by its last day, before the closing of the month reads the expenses
    depreciation = frappe.get_doc(
        {
            "doctype": DOCTYPE, "organization": doc.organization, "period_month": doc.period_month,
            "posting_date": get_last_day(doc.period_month), "posting_time": POSTING_TIME, "created_by_closing": 1,
        }
    )
    fill_assets(depreciation)
    depreciation.insert(ignore_permissions=True)
    depreciation.submit()
    return StepResult("done", [_("Створено і проведено нарахування амортизації {0}").format(depreciation.name)])
