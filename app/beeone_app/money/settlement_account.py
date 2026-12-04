# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Kind «Інші розрахунки з контрагентами» of the money documents: fields `ledger_account`, `other_contract` (GRO-337).

Shared by Cash Receipt, Cash Payment, Bank Receipt and Bank Payment.
Source: docs/гроші/надходження-в-касу.md, видаток-з-каси.md, надходження-на-рахунок.md, списання-з-рахунку.md
(Поведінка полів › Рахунок розрахунків, Договір (інші розрахунки)).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, totals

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
    if code[:-1] in CASH_FLOW_ITEM_EXACT and len(code) == 4:
        return CASH_FLOW_ITEM_EXACT[code[:-1]]  # a subaccount of the second order (6851 of 685, T-2557)
    for prefix, predefined_id in CASH_FLOW_ITEM_PREFIXES.items():
        if code.startswith(prefix):
            return predefined_id
    return None


def cash_flow_item_by_account(account):
    """Name of the Cash Flow Item chosen by the account; None when the item is not defined or does not exist."""
    from beeone_app.money.data.cash_flow_items import get_predefined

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


# ---------------------------------------------------------------- choices and server checks (GRO-338)
#
# `ledger_account`: not group, on balance, first subconto «Контрагенти», except the money accounts (30х, 31х, 33х) and the
# settlements with customers and suppliers (36х, 371, 63х, 681), which have their own kinds. `other_contract`: contracts
# of the counterparty and the organization. The filters of the form answer «no restriction» while the document is being
# saved (the platform check has no verbatim messages); the totals handler throws the messages of the document.

EXCLUDED_ACCOUNT_PREFIXES = ("30", "31", "33", "36", "371", "63", "681")
COUNTERPARTY_SUBCONTO_REFERENCE = "Counterparty"
MESSAGE_ACCOUNT_REQUIRED = "Не заповнено поле „Рахунок розрахунків“"
MESSAGE_ACCOUNT_DENIED = "Рахунок {account} не можна вибрати для інших розрахунків з контрагентами"
MESSAGE_CONTRACT_REQUIRED = "Не заповнено поле „Договір (інші розрахунки)“"
MESSAGE_CONTRACT_DENIED = "Договір {contract} не належить контрагенту {counterparty}"


def _is_counterparty_kind(kind):
    return kind == "counterparty" or frappe.db.get_value("Subconto Kind", kind, "reference_doctype") == COUNTERPARTY_SUBCONTO_REFERENCE


def account_allowed(account):
    """True when the Ledger Account may be chosen for the kind «Інші розрахунки з контрагентами»."""
    values = frappe.db.get_value("Ledger Account", account, ["code", "is_group", "off_balance"], as_dict=True)
    if not values or values.is_group or values.off_balance:
        return False
    code = str(values.code or "").strip()
    if code.startswith(EXCLUDED_ACCOUNT_PREFIXES):
        return False
    first = frappe.get_all(
        "Ledger Account Subconto",
        filters={"parent": account, "parenttype": "Ledger Account"},
        pluck="subconto_kind",
        order_by="idx asc",
        limit=1,
    )
    return bool(first) and _is_counterparty_kind(first[0])


def allowed_accounts():
    """Names of the Ledger Accounts the kind allows."""
    rows = frappe.get_all("Ledger Account", filters={"is_group": 0, "off_balance": 0}, pluck="name")
    return [name for name in rows if account_allowed(name)]


def _saving(doc):
    return bool(getattr(doc, "_action", None))


def ledger_account_choice(doc, row=None):
    if _saving(doc):
        return {}
    return {"name": ["in", allowed_accounts() or [""]]}


def other_contract_choice(doc, row=None):
    if _saving(doc):
        return {}
    filters = {"counterparty": doc.get("counterparty") or "", "deletion_mark": 0}
    if doc.get("organization"):
        filters["organization"] = doc.get("organization")
    return filters


def check_settlement_fields(doc):
    """Server checks of `ledger_account` and `other_contract`; they run at save only, for the kind."""
    if getattr(doc, "_action", None) in (None, "cancel") or doc.get("operation_kind") != KIND:
        return
    account = doc.get("ledger_account")
    if not account:
        frappe.throw(MESSAGE_ACCOUNT_REQUIRED)
    # документ з 1С: рахунок розрахунків — як у 1С (поповнення електронного рахунку ПДВ — Дт 6412)
    if not account_allowed(account) and not frappe.flags.get("in_migration_utp"):
        code = frappe.db.get_value("Ledger Account", account, "code") or account
        frappe.throw(MESSAGE_ACCOUNT_DENIED.format(account=code))
    contract = doc.get("other_contract")
    writ_payment = (doc.doctype == "Bank Payment" and account == "6853" and doc.get("payment_order")
        and frappe.db.get_value("Payment Order", doc.payment_order, "writ_of_execution"))
    # документ з 1С без контрагента (поповнення електронного рахунку ПДВ, погашення кредиту банку): договору немає й у 1С
    from_1c_without_party = frappe.flags.get("in_migration_utp") and not doc.get("counterparty")
    if has_contract_subconto(account) and not contract and not writ_payment and not from_1c_without_party:
        frappe.throw(MESSAGE_CONTRACT_REQUIRED)
    if contract:
        values = frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "organization"], as_dict=True)
        if not values or values.counterparty != doc.get("counterparty") or (
            doc.get("organization") and values.organization != doc.get("organization")
        ):
            frappe.throw(MESSAGE_CONTRACT_DENIED.format(contract=contract, counterparty=doc.get("counterparty") or ""))


# account code prefix -> account of the management chart (docs: Рухи по регістрах › Управлінський, T-2284)
MANAGEMENT_ACCOUNT_PREFIXES = (
    ("40", "50.1"),
    ("46", "50.1"),
    ("671", "50.2"),
    ("672", "50.2"),
    ("50", "36"),
    ("531", "36"),
    ("55", "36"),
    ("60", "36"),
    ("684", "36"),
    ("685", "36"),
    ("377", "36"),
)


def management_account(code):
    """Account of the management chart for the code of `ledger_account`, None when the code has no correspondence."""
    code = str(code or "").strip()
    for prefix, account in MANAGEMENT_ACCOUNT_PREFIXES:
        if code.startswith(prefix):
            return account
    return None


def management_entries(doc, movements, receipt):
    """УП-ІР: the management entry of kind «Інші розрахунки з контрагентами» (empty for other kinds).

    The amounts are those of the «Грошові кошти» movement of the document; the money account is 10.1 (cash box) or
    10.2 (bank account); a receipt debits it and credits the account of `ledger_account`, a payment is the reverse.
    """
    if doc.get("operation_kind") != KIND or not doc.get("ledger_account"):
        return []
    account = management_account(frappe.db.get_value("Ledger Account", doc.ledger_account, "code"))
    cash = (movements.get("Cash Balance") or [None])[0]
    if not account or not cash:
        return []
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

    if cash["cash_account_type"] == "Cash Box":
        money, money_values = "10.1", (("Cash Box", cash["cash_account"]),)
    else:
        money, money_values = "10.2", (cash["cash_account"],)
    other_values = ()
    if account == "36":
        other_values = (doc.get("counterparty"), doc.get("other_contract") if doc.get("contract_subconto") else None)
    amount, currency_amount = abs(cash["amount"]), abs(cash["amount_currency"])
    if not amount:
        return []
    side = "debit" if receipt else "credit"
    resources = {f"currency_{side}": cash["currency"], f"currency_amount_{side}": currency_amount}
    content = ("УП-ІР-1 Надходження за іншими розрахунками" if receipt else "УП-ІР-2 Видаток за іншими розрахунками")
    if receipt:
        entry = _entry(doc, _chart(), money, account, amount, content, money_values, other_values, **resources)
    else:
        entry = _entry(doc, _chart(), account, money, amount, content, other_values, money_values, **resources)
    return [entry]


def register(doctype):
    """Register the «При зміні» handlers of the fields for the money document `doctype`."""
    on_change(doctype, "ledger_account")(on_change_ledger_account)
    on_change(doctype, "operation_kind")(on_change_kind)
    on_change(doctype, "counterparty")(on_change_party)
    on_change(doctype, "organization")(on_change_party)
    choice(doctype, "ledger_account")(ledger_account_choice)
    choice(doctype, "other_contract")(other_contract_choice)
    totals(doctype)(check_settlement_fields)
