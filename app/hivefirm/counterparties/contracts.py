# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Main contract of a counterparty and the default contract choice (KNT-024).

Source of truth: docs/контрагенти/контрагенти.md, "Поведінка полів › Основний договір" and "Алгоритми › А1".
"""

import frappe
from frappe.utils import getdate

CONTRACT = "Counterparty Contract"
MAIN_CONTRACT_NAME = "Основний"
_FIELDS = ["name", "organization", "contract_kind", "valid_until", "deletion_mark"]


def _is_valid(row, organization, kind, date) -> bool:
    """Matches the organization and the kind, is not marked for deletion and has not expired on the date."""
    if row.organization != organization or row.deletion_mark:
        return False
    if kind and row.contract_kind != kind:
        return False
    return not row.valid_until or getdate(row.valid_until) >= date


def get_default_contract(counterparty, organization, kind=None, date=None):
    """A1: the main contract if it fits, else the first fitting one by date and name, else None.

    Without `kind` (money documents) the kind is not taken into account.
    """
    date = getdate(date)
    main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
    if main:
        row = frappe.db.get_value(CONTRACT, main, _FIELDS, as_dict=True)
        if row and _is_valid(row, organization, kind, date):
            return row.name
    rows = frappe.get_all(
        CONTRACT,
        filters={"counterparty": counterparty, "organization": organization, "deletion_mark": 0},
        fields=_FIELDS,
        order_by="contract_date asc, contract_name asc, creation asc",
    )
    for row in rows:
        if _is_valid(row, organization, kind, date):
            return row.name
    return None


def resolve_contract(counterparty, organization, kind, date):
    """A1 plus the automatic "Основний" contract while contracts are not kept (`use_contracts` off)."""
    contract = get_default_contract(counterparty, organization, kind, date)
    if contract:
        return contract
    from hivefirm.company.settings import get_setting, is_enabled

    if is_enabled("use_contracts"):
        return None
    doc = frappe.new_doc(CONTRACT)
    doc.update(
        {
            "counterparty": counterparty,
            "organization": organization,
            "contract_kind": kind,
            "contract_name": MAIN_CONTRACT_NAME,
            "contract_date": getdate(date),
            "settlement_currency": get_setting("accounting_currency"),
            "settlement_mode": "by_contract",
        }
    )
    doc.flags.ignore_permissions = True
    doc.insert()  # after_insert makes it the main contract while the field is empty
    return doc.name


def set_main_if_empty(contract):
    """The first contract of a counterparty becomes its main contract while the field is empty."""
    if frappe.db.get_value("Counterparty", contract.counterparty, "main_contract"):
        return
    frappe.db.set_value("Counterparty", contract.counterparty, "main_contract", contract.name)


@frappe.whitelist()
def make_main(contract):
    """The "Зробити основним" command: the contract becomes the main contract of its counterparty."""
    counterparty = frappe.db.get_value(CONTRACT, contract, "counterparty")
    if not counterparty:
        frappe.throw(f"Договір „{contract}“ не знайдено")
    doc = frappe.get_doc("Counterparty", counterparty)
    doc.main_contract = contract
    doc.save()
    return contract
