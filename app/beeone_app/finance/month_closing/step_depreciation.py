# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Month closing step «Амортизація майна» (А5): the posted «Нарахування амортизації» of the month, created when absent."""

import frappe
from frappe import _
from frappe.utils import formatdate, get_last_day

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
    # the volume of the month of a production-method asset is not known to the closing: the row waits for the accountant
    # (it would fail the posting with «Вкажіть обсяг продукції»), the step reports it (T-2827)
    skipped = [row for row in depreciation.get("assets") if row.depreciation_method == "production" and not row.production_volume]
    for row in skipped:
        depreciation.remove(row)
    skipped_messages = [
        _("Актив „{0}“ з виробничим методом пропущено: не вказано обсяг продукції за місяць").format(row.asset) for row in skipped
    ]
    if not depreciation.get("assets"):
        # no asset to depreciate: an empty posted document would only be counted as «без проводок» by К0 (T-2847)
        month = formatdate(doc.period_month, "MM.yyyy")
        return StepResult("done", [_("Немає майна для нарахування амортизації за {0}").format(month)] + skipped_messages)
    for number, row in enumerate(depreciation.get("assets"), 1):
        row.idx = number
    depreciation.insert(ignore_permissions=True)
    depreciation.submit()
    messages = [_("Створено і проведено нарахування амортизації {0}").format(depreciation.name)]
    return StepResult("done", messages + skipped_messages)
