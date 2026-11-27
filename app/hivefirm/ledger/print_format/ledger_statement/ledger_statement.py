# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Print form «Бухгалтерська довідка» (`ledger_statement`) of Ledger Operation (BUH-107).

Source of truth: docs/бухоблік/операція-бухгалтерська.md, "Друковані форми". Always Ukrainian.
"""

import frappe
from frappe import _
from frappe.utils import flt, formatdate
from frappe.desk.search import get_link_title

LANG = "uk"
SUBCONTO_SLOTS = (1, 2, 3)


def money(value):
    """350.5 -> '350,50'; thousands separated by a non-breaking space."""
    return f"{flt(value):,.2f}".replace(",", " ").replace(".", ",")


def subconto_text(row, side):
    """Subconto values of one side, comma-separated in slot order."""
    parts = []
    for i in SUBCONTO_SLOTS:
        value = row.get(f"subconto_{side}_{i}")
        if not value:
            continue
        doctype = row.get(f"subconto_{side}_doctype_{i}")
        parts.append((get_link_title(doctype, value) if doctype else None) or value)
    return ", ".join(parts)


def responsible_name(organization, kind, date):
    """Person of the responsible kind valid on the date (latest `valid_from` not after it)."""
    filters = {"organization": organization, "responsible_kind": kind, "deletion_mark": 0}
    if date:
        filters["valid_from"] = ("<=", date)
    rows = frappe.get_all(
        "Responsible Person", filters=filters, fields=["person_name", "employee"],
        order_by="valid_from desc, creation desc", limit=1,
    )
    if not rows:
        return ""
    return rows[0].person_name or (
        frappe.db.get_value("Employee", rows[0].employee, "title") if rows[0].employee else ""
    ) or ""


@frappe.whitelist()
def get_print_context(name):
    """Everything the template shows, text in Ukrainian whatever the user's language is."""
    doc = frappe.get_doc("Ledger Operation", name)
    doc.check_permission("print")

    def t(text):
        return _(text, LANG)

    return frappe._dict(
        title=t("Accounting statement"),
        labels=frappe._dict(
            organization=t("Organization"),
            number=t("Number"),
            date=t("Date"),
            content=t("Operation Content"),
            dr=t("Dr"),
            cr=t("Cr"),
            subconto_dr=t("Subconto Dr"),
            subconto_cr=t("Subconto Cr"),
            amount=t("Amount"),
            entry_content=t("Entry Content"),
            total=t("Total"),
            chief_accountant=t("Chief accountant"),
            executor=t("Executor"),
        ),
        organization=get_link_title("Organization", doc.organization) or doc.organization,
        date=formatdate(doc.posting_date, "dd.mm.yyyy"),
        rows=[
            frappe._dict(
                account_dr=r.account_dr,
                account_cr=r.account_cr,
                subconto_dr=subconto_text(r, "dr"),
                subconto_cr=subconto_text(r, "cr"),
                amount=money(r.amount),
                content=r.content or "",
            )
            for r in doc.entries
        ],
        total=money(doc.document_amount),
        chief_accountant=responsible_name(doc.organization, "chief_accountant", doc.posting_date),
        executor=(
            frappe.db.get_value("Employee", doc.responsible, "title") if doc.responsible else ""
        ) or "",
    )
