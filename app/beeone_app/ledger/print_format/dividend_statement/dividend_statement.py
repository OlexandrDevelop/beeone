# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print form «Довідка про нарахування дивідендів» (`dividend_statement`) of Dividend Accrual (BUH-265).

Source of truth: docs/бухоблік/нарахування-дивідендів.md, "Друковані форми". Always Ukrainian: the texts are Ukrainian
literals, so the form does not depend on the user's language or the translation switch.
"""

import frappe
from frappe.utils import flt, formatdate, getdate
from frappe.desk.search import get_link_title

from beeone_app.ledger.print_format.closing_statement.closing_statement import money, responsible_name

LABELS = {
    "organization": "Організація",
    "decision": "Рішення (протокол)",
    "profit_period": "Період прибутку",
    "comment": "Коментар",
    "founder": "Учасник",
    "share": "Частка, %",
    "amount": "Сума дивідендів",
    "pit": "ПДФО",
    "military_levy": "Військовий збір",
    "net": "До виплати",
    "total": "Разом",
    "head": "Керівник",
    "chief_accountant": "Головний бухгалтер",
    "not_posted": "Не проведено",
}


def _share(value):
    return f"{flt(value, 4):,.4f}".replace(",", "\u00a0").replace(".", ",")


@frappe.whitelist()
def get_print_context(name):
    """Everything the template shows, in Ukrainian whatever the user's language is."""
    doc = frappe.get_doc("Dividend Accrual", name)
    doc.check_permission("print")
    day = getdate(doc.posting_date)
    rows = []
    for idx, row in enumerate(doc.founders, 1):
        rows.append(
            frappe._dict(
                idx=idx,
                founder=get_link_title("Counterparty", row.founder) or row.founder,
                share=_share(row.share),
                amount=money(row.amount),
                pit=money(row.pit),
                military_levy=money(row.military_levy),
                net=money(row.net),
            )
        )
    sums = lambda field: money(sum(flt(r.get(field)) for r in doc.founders))
    return frappe._dict(
        title=f"Довідка про нарахування дивідендів № {doc.get('number') or doc.name} від {formatdate(day, 'dd.mm.yyyy')}",
        labels=LABELS,
        watermark="" if doc.docstatus == 1 else LABELS["not_posted"],
        organization=get_link_title("Organization", doc.organization) or doc.organization,
        decision=doc.decision or "",
        profit_period=doc.profit_period or "",
        comment=doc.comment or "",
        rows=rows,
        total_share=_share(sum(flt(r.share) for r in doc.founders)),
        total_amount=money(doc.total_amount or sum(flt(r.amount) for r in doc.founders)),
        total_pit=sums("pit"),
        total_military_levy=sums("military_levy"),
        total_net=sums("net"),
        head=responsible_name(doc.organization, "head", day),
        chief_accountant=responsible_name(doc.organization, "chief_accountant", day),
    )
