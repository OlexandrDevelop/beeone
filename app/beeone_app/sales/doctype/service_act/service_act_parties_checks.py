# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: save checks of the header — organization, counterparty, contract, customer order, department, number (PRD-090).

Source of truth: docs/продажі/акт-виконаних-робіт.md (section «Поведінка полів › Шапка»).
"""

import frappe
from frappe import _

from beeone_app.sales.doctype.service_act.service_act_registry import save_check

DOCTYPE = "Service Act"
CONTRACT_KIND = "with_customer"
DEPARTMENT_TYPE = "department"


@save_check
def check_parties(doc):
    for fieldname, label in (
        ("organization", "Організація"),
        ("counterparty", "Контрагент"),
        ("department", "Підрозділ"),
    ):
        if not doc.get(fieldname):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
    _check_number(doc)
    _check_counterparty(doc)
    _check_contract(doc)
    _check_order(doc)
    _check_department(doc)


def _check_number(doc):
    """The number is unique within the organization and the year."""
    if not doc.get("name") or not doc.is_new():
        return
    year = str(doc.get("posting_date") or "")[:4]
    rows = frappe.get_all(
        DOCTYPE,
        filters={"name": doc.name, "organization": doc.organization, "docstatus": ["<", 2]},
        fields=["posting_date"],
    )
    if any(str(row.posting_date or "")[:4] == year for row in rows):
        frappe.throw(_("Номер „{0}“ уже використовується").format(doc.name), frappe.DuplicateEntryError)


def _check_counterparty(doc):
    if frappe.db.get_value("Counterparty", doc.counterparty, "is_group"):
        frappe.throw(
            _("„{0}“ — група контрагентів, вибрати можна лише елемент").format(doc.counterparty),
            frappe.ValidationError,
        )


def _check_contract(doc):
    if not doc.get("contract"):
        return
    contract = frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
    )
    if not contract or (contract.counterparty, contract.organization, contract.contract_kind) != (
        doc.counterparty,
        doc.organization,
        CONTRACT_KIND,
    ):
        frappe.throw(
            _("Договір „{0}“ не належить контрагенту „{1}“").format(doc.contract, doc.counterparty),
            frappe.ValidationError,
        )


def _check_order(doc):
    if not doc.get("customer_order"):
        return
    order = frappe.db.get_value("Customer Order", doc.customer_order, ["counterparty", "organization"], as_dict=True)
    if not order or (order.counterparty, order.organization) != (doc.counterparty, doc.organization):
        frappe.throw(
            _("Замовлення „{0}“ належить іншому контрагенту").format(doc.customer_order), frappe.ValidationError
        )


def _check_department(doc):
    if frappe.db.get_value("Business Unit", doc.department, "unit_type") != DEPARTMENT_TYPE:
        frappe.throw(
            _("Структурна одиниця „{0}“ не є підрозділом").format(doc.department), frappe.ValidationError
        )
