# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Month closing step «Перевірка перед закриттям» (А1): fills the table of the remarks, writes no movements.

`error` blocks the next steps, `warning` only informs; the unposted documents of the month are warnings.
"""

import frappe
from frappe import _
from frappe.utils import add_months, get_last_day, getdate

from beeone_app.finance.month_closing import DOCTYPE, StepResult, d


def _drafts(doc) -> list[dict]:
    """The documents of the month that are not posted and not marked for deletion."""
    from frappe.beeone.registers import meta

    found = []
    for doctype in sorted(meta.movement_doctypes()):
        doc_meta = frappe.get_meta(doctype)
        if doctype in (DOCTYPE, "Ledger Period Closing") or not doc_meta.is_submittable:
            continue
        if not doc_meta.has_field("organization") or not doc_meta.has_field("posting_date"):
            continue
        filters = {
            "organization": doc.organization,
            "docstatus": 0,
            "posting_date": ["between", [doc.period_month, get_last_day(doc.period_month)]],
        }
        if doc_meta.has_field("deletion_mark"):
            filters["deletion_mark"] = 0
        for name in frappe.get_all(doctype, filters=filters, pluck="name", order_by="name asc"):
            found.append({"document_type": doctype, "document": name})
    return found


def _missing_rates(doc) -> list[str]:
    """Currencies that have a cash balance at the end of the month and no rate on or before the last day."""
    from beeone_app.company.settings import get_setting

    accounting = get_setting("accounting_currency")
    rows = frappe.db.sql(
        """select currency from `tabCash Balance`
        where organization = %(organization)s and posting_date <= %(end)s
        and currency is not null and currency != ''
        group by currency having sum(amount_currency) != 0""",
        {"organization": doc.organization, "end": get_last_day(doc.period_month)},
    )
    missing = []
    for (currency,) in rows:
        if currency == accounting:
            continue
        if not frappe.db.exists("Currency Rate", {"currency": currency, "rate_date": ["<=", get_last_day(doc.period_month)]}):
            missing.append(currency)
    return missing


def _previous_not_closed(doc) -> str | None:
    previous = frappe.db.get_value(
        DOCTYPE,
        {
            "organization": doc.organization,
            "period_month": add_months(getdate(doc.period_month), -1),
            "docstatus": ["!=", 2],
            "name": ["!=", doc.name or ""],
        },
        ["name", "closing_state"],
        as_dict=True,
    )
    return previous.name if previous and previous.closing_state != "closed" else None


def collect(doc) -> list[dict]:
    """The remarks of the check as rows of the table: severity, document_type, document, message."""
    from beeone_app.company import policy

    issues = []
    # an unposted document is a remark, as in 1С: an order not agreed, a payment order not yet paid by the bank and a draft
    # shipment do not touch the books and do not stop the closing
    for draft in _drafts(doc):
        issues.append({"severity": "warning", **draft, "message": _("Документ не проведено")})
    for currency in _missing_rates(doc):
        issues.append({"severity": "error", "message": _("Немає курсу валюти {0} на кінець місяця").format(currency)})
    if not policy.policy_on_date(doc.organization, doc.period_month):
        issues.append({"severity": "error", "message": _("Не задано облікову політику на {0}").format(doc.period_month)})
    previous = _previous_not_closed(doc)
    if previous:
        issues.append(
            {
                "severity": "error",
                "document_type": DOCTYPE,
                "document": previous,
                "message": _("Закриття попереднього місяця не завершено"),
            }
        )
    return issues


def run_check(doc) -> StepResult:
    issues = collect(doc)
    doc.set("issues", [])
    for number, issue in enumerate(issues, start=1):
        doc.append("issues", {"idx": number, **issue})
    errors = sum(1 for issue in issues if issue["severity"] == "error")
    if errors:
        return StepResult("failed", [_("У перевірці є помилки: {0}").format(errors)])
    warnings = len(issues)
    return StepResult("done", [_("Зауважень: {0}").format(warnings)] if warnings else [_("Помилок немає")])
