# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Subconto of a posting rule entry (docs/бухоблік/проводки-документів.md, «Позначення в таблиці»).

The rules name a subconto by the code of its kind (К = ``counterparty``, Д = ``contract``, ДР = ``settlement_document``,
Н = ``item``, НГ = ``item_category``, С = ``warehouse``, П = ``department``, Кс = ``cash_box``, БР = ``bank_account``,
СРГК = ``cash_flow_item``, СДВ = ``income_expense_item``, Пр = ``employee``, НА = ``fixed_asset``, ПЗ = ``tax_kind``).
``build`` returns the dict ``{kind: value}`` that ``write_entries`` passes as ``subconto_dr`` / ``subconto_cr``; the value of
a dynamic kind is the pair ``(DocType, value)``. The order of the dict is the order of the table «Субконто» of the account.
"""

import re

import frappe
from frappe import _

LEDGER_ACCOUNT = "Ledger Account"

# abbreviation of the docs table -> code of the kind
ABBREVIATIONS = {
    "К": "counterparty",
    "Д": "contract",
    "ДР": "settlement_document",
    "Н": "item",
    "НГ": "item_category",
    "С": "warehouse",
    "П": "department",
    "Кс": "cash_box",
    "БР": "bank_account",
    "СРГК": "cash_flow_item",
    "СДВ": "income_expense_item",
    "Пр": "employee",
    "НА": "fixed_asset",
    "ПЗ": "tax_kind",
}


def _account(account: str):
    name = account if frappe.db.exists(LEDGER_ACCOUNT, account) else frappe.db.get_value(LEDGER_ACCOUNT, {"code": account})
    if not name:
        frappe.throw(_("Ledger Account {0} not found").format(account), frappe.ValidationError)
    return frappe.get_cached_doc(LEDGER_ACCOUNT, name)


def _pair(kind: str, value):
    """(DocType, value) of a dynamic kind; a document object gives its own DocType and name."""
    if isinstance(value, (tuple, list)) and len(value) == 2:
        return value[0], value[1]
    if hasattr(value, "doctype") and hasattr(value, "name"):
        return value.doctype, value.name
    frappe.throw(_("Subaccount {0} requires a DocType and a value").format(kind), frappe.ValidationError)


def _check_doctype(kind_doc, doctype: str) -> None:
    allowed = [part for part in re.split(r"[,\n]", kind_doc.allowed_doctypes or "") if part.strip()]
    if doctype not in [part.strip() for part in allowed]:
        frappe.throw(
            _("Document «{0}» cannot be the subconto «{1}»").format(doctype, kind_doc.kind_name), frappe.ValidationError
        )


def _settled_as_whole(contract) -> bool:
    """A contract settled «за договором в цілому» keeps no settlement document in the entries (as in 1C: the subconto
    «Документ розрахунків» is filled only for a contract settled by documents)."""
    if not contract or not isinstance(contract, str):
        return False
    return frappe.get_cached_value("Counterparty Contract", contract, "settlement_mode") == "by_contract"


def build(account: str, **values) -> dict:
    """Subconto of one side of an entry for the keyword values ``kind_code=value``.

    The result has the kinds of the account that got a value, in the order of the account; empty values are dropped (the
    platform writes an empty slot). A kind the account does not have, with a value, is an error. For a dynamic kind the value
    is ``(DocType, value)`` and the DocType must be in ``allowed_doctypes`` of the kind. The settlement document of a
    contract settled as a whole is dropped.
    """
    doc = _account(account)
    defined = [row.subconto_kind for row in doc.get("subconto") or []]
    for kind, value in values.items():
        if value and kind not in defined:
            frappe.throw(
                _("{0}: subconto is not defined on the account {1}").format(kind, doc.name), frappe.ValidationError
            )

    if values.get("settlement_document") and _settled_as_whole(values.get("contract")):
        values = {**values, "settlement_document": None}

    result = {}
    for kind in defined:
        value = values.get(kind)
        if not value:
            continue
        kind_doc = frappe.get_cached_doc("Subconto Kind", kind)
        if kind_doc.is_dynamic:
            doctype, name = _pair(kind, value)
            if not name:
                continue
            _check_doctype(kind_doc, doctype)
            result[kind] = (doctype, name)
        else:
            result[kind] = value
    return result
