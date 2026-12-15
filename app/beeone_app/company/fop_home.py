# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The home screen «Мій ФОП» of the simple mode: one call with every figure the screen shows.

The figures are the ones of the desktop widgets (`desk_widgets/fop.py`), so the home screen, the widgets and the mobile
screen never disagree; a part the user may not read or that fails is `None`, the rest still shows.
"""

import frappe
from frappe.utils import flt, getdate, nowdate

from beeone_app.company import fop_mode
from beeone_app.desk_widgets import fop

INVOICE = "Sales Invoice for Payment"
INVOICES = 5
GROUPS = {"simplified_1": "1 група", "simplified_2": "2 група", "simplified_3": "3 група"}


def _safe(fn):
    try:
        data = fn()
    except Exception:
        frappe.clear_last_message()
        return None
    return None if not data or data.get("empty") else data


def _organization(org):
    from beeone_app.company.policy import policy_on_date

    title = frappe.db.get_value("Organization", org, "title") or org
    policy = policy_on_date(org, nowdate()) or {}
    group = GROUPS.get(policy.get("tax_system"))
    rate = flt(policy.get("single_tax_rate"))
    parts = [p for p in (group, f"{rate:g} %" if rate else None) if p]
    return {"name": org, "title": title, "regime": " · ".join(parts)}


def _pending(org):
    """Bank receipts the user still has to answer «дохід чи ні» (the yellow rows of «Доходи»), this year."""
    from beeone_app.money import fop_income

    today = getdate(nowdate())
    return len(fop_income._line_rows(org, today.replace(month=1, day=1), today))


def _invoices(org):
    from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_status as status

    frappe.has_permission(INVOICE, "read", throw=True)
    rows = frappe.get_list(
        INVOICE, filters={"organization": org, "deletion_mark": 0},
        fields=["name", "number", "posting_date", "counterparty", "document_amount", "currency", "docstatus"],
        order_by="posting_date desc, creation desc", limit_page_length=INVOICES)
    states = status.list_statuses([r.name for r in rows]) if rows else {}
    names = dict(frappe.get_all("Counterparty", filters={"name": ["in", [r.counterparty for r in rows] or [""]]},
                                fields=["name", "counterparty_name"], as_list=True))
    return [{"name": r.name, "number": r.number or r.name, "date": str(r.posting_date), "client": names.get(r.counterparty) or "",
             "amount": flt(r.document_amount, 2), "currency": r.currency,
             "status": (states.get(r.name) or {}).get("status") or ""} for r in rows]


@frappe.whitelist()
def get_home() -> dict:
    org = fop.organization()
    if not org:
        return {"empty": 1}
    return {
        "organization": _safe(lambda: _organization(org)),
        "income": _safe(fop.income),
        "limit": _safe(fop.limit),
        "due": _safe(fop.due),
        "report": _safe(fop.reports),
        "receipts": _safe(fop.receipts),
        "invoices": _safe(lambda: {"items": _invoices(org)}),
        "pending": _safe(lambda: {"count": _pending(org)}),
        "bank": _safe(lambda: {"connected": not any(a["key"] == "bank" for a in fop.actions()["items"])}),
        "premium": fop_mode.fop_premium(),
        "today": nowdate(),
    }
