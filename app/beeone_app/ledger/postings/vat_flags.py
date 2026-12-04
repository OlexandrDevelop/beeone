# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""VAT flags of posting rules (docs/бухоблік/проводки-документів.md, А7).

A payer shows VAT in separate entries (643 / 644); a non-payer keeps VAT inside the income / the stock value and has
no VAT entries. Tax liabilities (Дт 643 Кт 641) and tax credit (Дт 641 Кт 644) are written only by the documents of the
subsystem «пдв»; sales and purchase documents write only 643 / 644.
"""

from frappe.beeone.registers import posting

from beeone_app.company.policy import last_values

PAYER = "payer"
NON_PAYER = "non_payer"
VAT_SUBSYSTEM_DOCTYPES = ("Tax Invoice", "Tax Invoice Adjustment", "Incoming Tax Invoice")
# accounts written only by the documents of the subsystem «пдв»
TAX_ACCOUNT = "641"
VAT_ACCOUNTS = ("643", "644")


def is_vat_payer(organization: str, date) -> bool:
    """Whether the organization is a VAT payer on the date, by its accounting policy (the last record up to the date)."""
    if not organization:
        return False
    values = last_values(organization, date)
    return bool(values and values.get("vat_payer"))


def vat_mode(doc) -> str:
    """``payer`` or ``non_payer`` for the organization of the document on the document date."""
    moment = posting.document_moment(doc)
    return PAYER if is_vat_payer(doc.get("organization"), moment.date) else NON_PAYER


def may_write_641(doc) -> bool:
    """Only the documents of the subsystem «пдв» write 641; sales and purchase documents never do."""
    return doc.doctype in VAT_SUBSYSTEM_DOCTYPES
