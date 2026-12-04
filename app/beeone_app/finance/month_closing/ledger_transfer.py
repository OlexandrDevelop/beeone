# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Передати в бухоблік» of the Month Closing (docs/фінанси/закриття-місяця.md, `transfer_to_ledger`; T-2550).

As in УНФ the management closing of a month passes its results to the regulated ledger: when the flag is on and all the
enabled steps are done, posting creates (or reposts) «Закриття періоду (бухоблік)» of the same organization and month and
posts it; its step К1 reads the cost corrections of the management closing. The cancel of the management closing cancels
that ledger closing first. Both run in the closure context: the lock date the step «Блокування періоду» has just set does
not stop them. A failed step of the ledger closing does not fail the management closing: it is reported to the user and
stays in the table of the ledger closing.
"""

import frappe
from frappe import _
from frappe.beeone.period_closure import closure_context

LEDGER_CLOSING = "Ledger Period Closing"
NOT_KEPT = "Бухоблік не ведеться: передача неможлива"


def ledger_kept(doc) -> bool:
    from beeone_app.ledger.policy import ledger_enabled_on

    return bool(doc.get("organization") and doc.get("posting_date") and ledger_enabled_on(doc.organization, doc.posting_date))


def default_flag(doc) -> None:
    """On when the organization keeps the regulated ledger in the month (the change of the organization or the month)."""
    doc.transfer_to_ledger = int(ledger_kept(doc))


def validate(doc) -> None:
    if doc.get("transfer_to_ledger") and doc.get("organization") and doc.get("posting_date") and not ledger_kept(doc):
        frappe.throw(_(NOT_KEPT))


def _existing(doc):
    return frappe.db.get_value(
        LEDGER_CLOSING,
        {"organization": doc.organization, "period": doc.period_month, "docstatus": ["!=", 2]},
        ["name", "docstatus"],
        as_dict=True,
    )


def transfer(doc) -> str | None:
    """Create or repost the ledger closing of the month and post it; returns its name (None when nothing is passed)."""
    if not doc.get("transfer_to_ledger") or doc.closing_state != "closed":
        return None
    with closure_context():
        found = _existing(doc)
        if found and found.docstatus == 1:
            closing = frappe.get_doc(LEDGER_CLOSING, found.name)
            closing.flags.ignore_permissions = True
            closing.repost()
        else:
            closing = (
                frappe.get_doc(LEDGER_CLOSING, found.name)
                if found
                else frappe.get_doc({"doctype": LEDGER_CLOSING, "organization": doc.organization, "period": doc.period_month})
            )
            closing.flags.ignore_permissions = True
            if not found:
                closing.insert()
            closing.submit()
    closing.reload()
    frappe.db.set_value(doc.doctype, doc.name, "ledger_closing", closing.name, update_modified=False)
    doc.ledger_closing = closing.name
    if closing.closing_state == "error":
        frappe.msgprint(
            _("Закриття періоду (бухоблік) {0} виконано з помилками: перевірте його кроки").format(closing.name),
            indicator="orange",
            alert=True,
        )
    return closing.name


def cancel(doc) -> None:
    """The ledger closing that this closing posted is cancelled before the management one (a repost keeps it: `transfer`
    reposts it after the steps)."""
    name = doc.get("ledger_closing")
    if doc.flags.get("reposting") or not name or frappe.db.get_value(LEDGER_CLOSING, name, "docstatus") != 1:
        return
    with closure_context():
        closing = frappe.get_doc(LEDGER_CLOSING, name)
        closing.flags.ignore_permissions = True
        # the management closing that links to it is being cancelled right now
        closing.flags.ignore_links = True
        closing.cancel()
