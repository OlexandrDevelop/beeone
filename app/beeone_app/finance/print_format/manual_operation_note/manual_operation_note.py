# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print form «Бухгалтерська довідка» (`manual_operation_note`) of Manual Operation (FIN-477).

Source of truth: docs/фінанси/операція.md, "Друковані форми". Always Ukrainian: the texts are
Ukrainian literals, so the form does not depend on the user's language or the translation switch.
"""

import frappe
from frappe.desk.search import get_link_title
from frappe.utils import flt, formatdate

SUBCONTO_SLOTS = (1, 2, 3)

LABELS = {
    "organization": "Організація",
    "content": "Зміст операції",
    "number": "№",
    "debit": "Дебет",
    "credit": "Кредит",
    "amount": "Сума",
    "entry_content": "Зміст рядка",
    "total": "Разом",
    "executor": "Виконавець",
    "chief_accountant": "Головний бухгалтер",
    "not_posted": "Не проведено",
}


def money(value):
    """1000 -> '1 000,00'; thousands separated by a space (FND-009 format)."""
    return f"{flt(value):,.2f}".replace(",", "\u00a0").replace(".", ",")


def side_text(row, side):
    """Account code, then the subconto titles in slot order (empty ones skipped), joined by '; '."""
    parts = [row.get(f"{side}_account") or ""]
    for i in SUBCONTO_SLOTS:
        value = row.get(f"subconto_{side}_{i}")
        if not value:
            continue
        doctype = row.get(f"subconto_{side}_type_{i}")
        parts.append((get_link_title(doctype, value) if doctype else None) or value)
    return "; ".join(p for p in parts if p)


@frappe.whitelist()
def get_print_context(name):
    """Everything the template shows, in Ukrainian whatever the user's language is."""
    doc = frappe.get_doc("Manual Operation", name)
    doc.check_permission("print")

    date = formatdate(doc.posting_date, "dd.mm.yyyy")
    return frappe._dict(
        title=f"Бухгалтерська довідка № {doc.get('number') or doc.name} від {date}",
        labels=frappe._dict(LABELS),
        organization=get_link_title("Organization", doc.organization) or doc.organization,
        content=doc.content or "",
        rows=[
            frappe._dict(
                idx=i,
                debit=side_text(r, "debit"),
                credit=side_text(r, "credit"),
                amount=money(r.amount),
                content=r.entry_content or "",
            )
            for i, r in enumerate(doc.entries, 1)
        ],
        total=money(doc.total_amount),
        watermark=LABELS["not_posted"] if doc.docstatus != 1 else "",
    )
