# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Debt Offset: save checks of the header — number, operation kind, organization, counterparty (VZR-020).
Source of truth: docs/взаєморозрахунки/взаємозалік.md (section «Поведінка полів › Шапка»)."""

import frappe
from frappe import _

from beeone_app.settlements.doctype.debt_offset.debt_offset_registry import save_check

DOCTYPE = "Debt Offset"
KIND_OPTIONS = {"inter_organization": "use_multiple_organizations", "advance_offset": "use_contracts"}
LABELS = {"organization": "Організація", "operation_kind": "Вид операції", "counterparty": "Контрагент"}


def _setting(fieldname):
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


@save_check
def check_header(doc):
    _check_required(doc)
    _check_number(doc)
    _check_operation_kind(doc)
    _check_counterparty(doc)


def _check_required(doc):
    fields = ["organization", "operation_kind"]
    if doc.get("operation_kind") != "debt_transfer":
        fields.append("counterparty")
    for fieldname in fields:
        if not doc.get(fieldname):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(LABELS[fieldname])), frappe.MandatoryError)


def _check_number(doc):
    """The number is unique within the organization and the year."""
    if not doc.get("name"):
        return
    year = str(doc.get("posting_date") or "")[:4]
    others = frappe.get_all(
        DOCTYPE,
        filters={"name": doc.name, "organization": doc.organization, "docstatus": ["<", 2]},
        fields=["name", "posting_date"],
    )
    for other in others:
        if str(other.posting_date or "")[:4] == year and (doc.is_new() or other.name != doc.name):
            frappe.throw(_("Номер „{0}“ уже використовується").format(doc.name))


def _check_operation_kind(doc):
    option = KIND_OPTIONS.get(doc.get("operation_kind"))
    if option and not _setting(option):
        frappe.throw(_("Вид операції недоступний: опцію не ввімкнено"), frappe.ValidationError)


def _check_counterparty(doc):
    if doc.get("operation_kind") != "counter_claims" or not doc.get("counterparty"):
        return
    if doc.get("second_counterparty"):
        # the creditor is another counterparty (e.g. the supplier card of the same company): a buyer and a supplier
        buyer = frappe.db.get_value("Counterparty", doc.counterparty, "is_customer")
        supplier = frappe.db.get_value("Counterparty", doc.second_counterparty, "is_supplier")
        if not (buyer and supplier):
            frappe.throw(_("Контрагент не має зустрічних вимог"), frappe.ValidationError)
        return
    flags = frappe.db.get_value("Counterparty", doc.counterparty, ["is_customer", "is_supplier"], as_dict=True)
    if not flags or not (flags.is_customer and flags.is_supplier):
        frappe.throw(_("Контрагент не має зустрічних вимог"), frappe.ValidationError)
