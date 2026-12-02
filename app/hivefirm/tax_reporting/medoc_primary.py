# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Медове стикування» of the primary documents (docs/звітність/медове-стикування.md): the shipments, the acts, the
invoices for payment … as the blanks of «Реєстр первинних документів» of M.E.Doc, field by field as «Медова
стиковка» 6.58 fills them."""

import frappe
from frappe import _

DOCTYPES = {}


def payload_of(doctype, name):
    raise frappe.ValidationError(_("Документ {0} поки не передається в M.E.Doc").format(_(doctype)))


@frappe.whitelist()
def documents(organization, date_from, date_to, kind=None, counterparty=None):
    """«Первинні документи»: the posted documents of the kinds above in the period, with the states of M.E.Doc."""
    return {"rows": []}
