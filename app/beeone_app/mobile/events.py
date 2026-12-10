"""Push events of the mobile interface (T-2791; docs/компанія/мобільний-застосунок-керівника.md, «Push-сповіщення»).

The sending (devices, VAPID, the demo mode) is the core's (`frappe.beeone.mobile.push`); here are the events of the
manager: who gets them and what they say. A failure of a notification never breaks the document that caused it.
"""

import frappe
from frappe import _
from frappe.utils import flt

from frappe.beeone.mobile import push

PAYMENT_KIND = "customer_payment"
HEADS = ("Керівник",)


def events() -> list:
    """The hook `beeone_mobile_events`."""
    return [
        {"id": "payment_received", "label": _("Надійшла оплата від покупця"), "default": 1},
        {"id": "cash_gap", "label": _("Прогнозується касовий розрив"), "default": 1},
        {"id": "approval_needed", "label": _("Потрібне погодження"), "default": 1},
    ]


def _amount(value, currency) -> str:
    return f"{flt(value, 2):,.2f} {currency or ''}".replace(",", " ").strip()


def _safe(fn):
    try:
        return fn()
    except Exception:
        frappe.log_error(title="Mobile push event failed")
        return None


def on_payment_received(doc, method=None):
    """A buyer's payment was posted (a bank receipt or a cash receipt with the kind «Оплата від покупця»)."""
    if doc.get("operation_kind") != PAYMENT_KIND:
        return
    from beeone_app.money.cash_forecast.alerts import responsible_users

    def send():
        name = frappe.db.get_value("Counterparty", doc.counterparty, "counterparty_name") if doc.get("counterparty") else ""
        push.notify("payment_received", responsible_users(doc.organization), _("Надійшла оплата"),
                    f"{name or ''} {_amount(doc.document_amount, doc.currency)}".strip(), "/m#today")

    _safe(send)


def on_approval_needed(doc, method=None):
    """A payment request moved to «На погодженні»: the heads (except the author of the request) are asked to approve."""
    if doc.get("approval_state") != "pending" or not doc.has_value_changed("approval_state"):
        return

    def send():
        users = set(frappe.get_all("Has Role", filters={"role": ["in", HEADS], "parenttype": "User"}, pluck="parent"))
        users = {u for u in users if frappe.db.get_value("User", u, "enabled")} - {doc.owner, frappe.session.user}
        name = frappe.db.get_value("Counterparty", doc.counterparty, "counterparty_name") if doc.get("counterparty") else ""
        push.notify("approval_needed", users, _("Потрібне погодження"),
                    f"{name or ''} {_amount(doc.document_amount, doc.currency)}".strip(), "/m#approvals")

    _safe(send)


def on_cash_gap(user: str, subject: str, content: str):
    """The daily check made the alert of a cash gap for the user: the same text goes to their devices."""
    _safe(lambda: push.notify("cash_gap", [user], _("Касовий розрив"), subject, "/m#money"))
