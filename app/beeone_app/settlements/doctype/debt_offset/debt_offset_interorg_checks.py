# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Debt Offset: save checks of the kind «Між організаціями» — the sides and the mirror contracts (VZR-021).
Source of truth: docs/взаєморозрахунки/взаємозалік.md (section «Перевірки при записі і проведенні»)."""

import frappe
from frappe import _

from beeone_app.settlements.doctype.debt_offset.debt_offset_registry import save_check

KIND = "inter_organization"
LABELS = {
    "second_organization": "Друга організація",
    "second_counterparty": "Контрагент другої організації",
    "counterparty": "Контрагент",
}


@save_check
def check_interorg(doc):
    if doc.get("operation_kind") != KIND:
        return
    _check_required(doc)
    _check_organizations(doc)
    _check_own_counterparties(doc)
    _check_counterparties(doc)
    _check_mirror_contracts(doc)


def _check_required(doc):
    for fieldname in ("second_organization", "second_counterparty", "counterparty"):
        if not doc.get(fieldname):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(LABELS[fieldname])), frappe.MandatoryError)


def _check_organizations(doc):
    if doc.get("second_organization") == doc.get("organization"):
        frappe.throw(_("Друга організація має відрізнятися від першої"), frappe.ValidationError)


def _own_counterparty(organization):
    return frappe.db.get_value("Organization", organization, "own_counterparty") or None


def _check_own_counterparties(doc):
    for organization in (doc.get("organization"), doc.get("second_organization")):
        if not _own_counterparty(organization):
            title = frappe.db.get_value("Organization", organization, "title") or organization
            frappe.throw(
                _("У організації „{0}“ не задано контрагента: заповніть поле „Контрагент організації“").format(title),
                frappe.ValidationError,
            )


def _check_counterparties(doc):
    if doc.get("counterparty") != _own_counterparty(doc.get("second_organization")):
        frappe.throw(_("Контрагент не представляє другу організацію"), frappe.ValidationError)
    if doc.get("second_counterparty") != _own_counterparty(doc.get("organization")):
        frappe.throw(_("Контрагент не представляє першу організацію"), frappe.ValidationError)


def _check_mirror_contracts(doc):
    for table in ("customer_debts", "supplier_debts"):
        for row in doc.get(table) or []:
            if not row.get("mirror_contract"):
                frappe.throw(_("У рядку {0} не вибрано дзеркальний договір").format(row.get("idx")), frappe.MandatoryError)
