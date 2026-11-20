# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Kind «Інші розрахунки з контрагентами» of the money documents: fields `ledger_account`, `other_contract` (GRO-337).

Shared by Cash Receipt, Cash Payment, Bank Receipt and Bank Payment.
Source: docs/гроші/надходження-в-касу.md, видаток-з-каси.md, надходження-на-рахунок.md, списання-з-рахунку.md
(Поведінка полів › Рахунок розрахунків, Договір (інші розрахунки)).
"""

import frappe

from hivefirm.core.forms import on_change

KIND = "other_settlements"
CONTRACT_SUBCONTO_REFERENCE = "Counterparty Contract"

# account code prefix -> predefined id of the Cash Flow Item; the exact codes win over the prefixes
CASH_FLOW_ITEM_EXACT = {
    "46": "owner_contributions",
    "671": "dividends_paid",
    "672": "dividends_paid",
    "505": "loan_flows",
    "506": "loan_flows",
    "531": "lease_payments",
    "55": "loan_flows",
    "684": "interest_paid",
    "685": "loan_flows",
}
CASH_FLOW_ITEM_PREFIXES = {
    "50": "loan_flows",
    "60": "loan_flows",
}


def has_contract_subconto(account):
    """True when the Ledger Account has the subconto «Договори» (kind referencing Counterparty Contract)."""
    if not account:
        return False
    kinds = frappe.get_all("Ledger Account Subconto", filters={"parent": account, "parenttype": "Ledger Account"}, pluck="subconto_kind")
    for kind in kinds:
        if kind == "contract" or frappe.db.get_value("Subconto Kind", kind, "reference_doctype") == CONTRACT_SUBCONTO_REFERENCE:
            return True
    return False


def cash_flow_item_id(code):
    """Predefined id of the Cash Flow Item for the account code, None when the account has no item."""
    code = str(code or "").strip()
    if code in CASH_FLOW_ITEM_EXACT:
        return CASH_FLOW_ITEM_EXACT[code]
    for prefix, predefined_id in CASH_FLOW_ITEM_PREFIXES.items():
        if code.startswith(prefix):
            return predefined_id
    return None


def cash_flow_item_by_account(account):
    """Name of the Cash Flow Item chosen by the account; None when the item is not defined or does not exist."""
    from hivefirm.money.data.cash_flow_items import get_predefined

    code = frappe.db.get_value("Ledger Account", account, "code") if account else None
    predefined_id = cash_flow_item_id(code)
    if not predefined_id:
        return None
    try:
        return get_predefined(predefined_id)
    except KeyError:
        return None


def single_other_contract(doc):
    """The only contract of the counterparty with the organization of kind «Інше», else None."""
    if not (doc.get("counterparty") and doc.get("organization")):
        return None
    found = frappe.get_all(
        "Counterparty Contract",
        filters={
            "counterparty": doc.get("counterparty"),
            "organization": doc.get("organization"),
            "contract_kind": "other",
            "deletion_mark": 0,
        },
        pluck="name",
        limit=2,
    )
    return found[0] if len(found) == 1 else None


def fill_other_contract(doc):
    """Fill `other_contract` with the only contract when the field is visible and empty."""
    if doc.get("operation_kind") == KIND and doc.get("contract_subconto") and not doc.get("other_contract"):
        contract = single_other_contract(doc)
        if contract:
            doc.other_contract = contract


def apply_ledger_account(doc):
    """«При зміні» of `ledger_account`: the contract field, the Cash Flow Item."""
    account = doc.get("ledger_account")
    with_contract = has_contract_subconto(account)
    doc.contract_subconto = 1 if with_contract else 0
    if not with_contract:
        doc.other_contract = None
    else:
        fill_other_contract(doc)
    item = cash_flow_item_by_account(account)
    if item:
        doc.cash_flow_item = item


def on_change_ledger_account(doc, row=None):
    apply_ledger_account(doc)


def on_change_kind(doc, row=None):
    if doc.get("operation_kind") != KIND:
        doc.ledger_account = None
        doc.other_contract = None
        doc.contract_subconto = 0
    elif doc.get("ledger_account"):
        doc.contract_subconto = 1 if has_contract_subconto(doc.get("ledger_account")) else 0


def on_change_party(doc, row=None):
    """The counterparty or the organization changed: the contract of the other one is dropped, the only one is filled."""
    contract = doc.get("other_contract")
    if contract:
        values = frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "organization"], as_dict=True)
        if not values or values.counterparty != doc.get("counterparty") or values.organization != doc.get("organization"):
            doc.other_contract = None
    fill_other_contract(doc)


def register(doctype):
    """Register the «При зміні» handlers of the fields for the money document `doctype`."""
    on_change(doctype, "ledger_account")(on_change_ledger_account)
    on_change(doctype, "operation_kind")(on_change_kind)
    on_change(doctype, "counterparty")(on_change_party)
    on_change(doctype, "organization")(on_change_party)
