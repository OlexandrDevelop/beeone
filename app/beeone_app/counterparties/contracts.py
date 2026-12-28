# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Main contract of a counterparty and the default contract choice (KNT-024),
matching of contracts to a document (KNT-028).

Source of truth: docs/контрагенти/контрагенти.md, "Поведінка полів › Основний договір" and "Алгоритми › А1";
docs/контрагенти/договори-контрагентів.md, "Алгоритми › А2, А3" and "Форми › Форма вибору".
"""

import frappe
from frappe.utils import getdate

CONTRACT = "Counterparty Contract"
MAIN_CONTRACT_NAME = "Основний"
# Document type -> contract kind; None means any kind (money documents of other operations)
PURPOSE_KIND = {
    "sale": "with_customer",
    "customer_return": "with_customer",
    "invoice": "with_customer",
    "service_act": "with_customer",
    "work_order": "with_customer",
    "customer_receipt": "with_customer",
    "purchase": "with_supplier",
    "supplier_return": "with_supplier",
    "supplier_payment": "with_supplier",
    "commission_agent_report": "with_commission_agent",
    "consignor_report": "with_consignor",
    "money_other": None,
}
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
    from beeone_app.company.settings import get_setting, is_enabled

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
    # `modified` stays: the card may be open with unsaved changes while the contract is created from it
    frappe.db.set_value("Counterparty", contract.counterparty, "main_contract", contract.name, update_modified=False)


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


def _purpose_kind(purpose):
    if purpose not in PURPOSE_KIND:
        frappe.throw(f"Невідомий тип документа „{purpose}“")
    return PURPOSE_KIND[purpose]


def contract_matches(contract, counterparty, organization, purpose) -> bool:
    """A2: the owner, the organization and the kind fit the document and the contract is not marked for deletion.

    `contract` is a name or a row/doc. An expired contract still matches (only a warning in the document).
    """
    if isinstance(contract, str):
        contract = frappe.db.get_value(
            CONTRACT, contract, ["counterparty", "organization", "contract_kind", "deletion_mark"], as_dict=True
        )
    if not contract or contract.get("deletion_mark"):
        return False
    if contract.get("counterparty") != counterparty or contract.get("organization") != organization:
        return False
    kind = _purpose_kind(purpose)
    return kind is None or contract.get("contract_kind") == kind


def contracts_for_document(counterparty, organization, purpose, date) -> list[dict]:
    """Contracts fitting the document, the main one first, then by contract date (newest first).

    Source of the choice form; `expired` rows are shown grey.
    """
    date = getdate(date)
    kind = _purpose_kind(purpose)
    filters = {"counterparty": counterparty, "organization": organization, "deletion_mark": 0}
    if kind:
        filters["contract_kind"] = kind
    rows = frappe.get_all(
        CONTRACT,
        filters=filters,
        fields=["name", "contract_name", "organization", "settlement_currency", "valid_until", "contract_date"],
        order_by="contract_date desc, creation desc",
    )
    main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
    rows.sort(key=lambda r: r.name != main)  # stable: keeps the date order inside both groups
    return [
        {
            "name": r.name,
            "contract_name": r.contract_name,
            "organization": r.organization,
            "currency": r.settlement_currency,
            "valid_until": r.valid_until,
            "expired": bool(r.valid_until) and getdate(r.valid_until) < date,
        }
        for r in rows
    ]


def default_for_document(counterparty, organization, purpose, date):
    """A3: the default contract for a document, the kind by the document type (any kind for `money_other`)."""
    return resolve_contract(counterparty, organization, _purpose_kind(purpose), date)
