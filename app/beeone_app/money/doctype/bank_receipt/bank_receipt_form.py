# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Bank Receipt: behaviour of the header — creation, copy, date, kind, organization, bank account, currency, rate (GRO-140).

Source: docs/гроші/надходження-на-рахунок.md (Поведінка полів › Шапка), docs/гроші/надходження-в-касу.md#алгоритми (А1, А2, А4).
The algorithms А1, А2 are the shared ones of the money documents (cash_payment_form: get_rate, _recalculate_rows).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.money import operation_kinds
from beeone_app.money.doctype.cash_payment.cash_payment_form import (
    _recalculate_rows,
    _user_organization,
    get_rate,
    main_bank_account,
    main_business_line,
    main_cash_box,
)
from beeone_app.money.doctype.cash_receipt import cash_receipt_form as _cr

DOCTYPE = "Bank Receipt"
TABLES = {
    "payment_details": ("customer_payment", "supplier_refund"),
    "acquiring_details": ("from_acquirer",),
    "delivery_breakdown": ("from_delivery_service",),
}

# А4: operation kind -> (constant of BeeOne Settings or None, predefined id of the Cash Flow Item)
CASH_FLOW_ITEMS = {
    "customer_payment": ("cash_flow_item_customer_receipts", "customer_receipts"),
    "supplier_refund": (None, "supplier_payments"),
    "from_acquirer": (None, "acquiring"),
    "from_delivery_service": (None, "customer_receipts"),
    "collection": (None, "transfer"),
    "loan_received": (None, "loans"),
    "currency_sale": (None, "currency_exchange"),
    "pfu_reimbursement": (None, "other_receipts"),
    "other": (None, "other_receipts"),
}

# fields that belong to some kinds only
KIND_FIELDS = {
    "counterparty": ("customer_payment", "supplier_refund", "loan_received", "pfu_reimbursement", "other_settlements"),
    "counterparty_bank_account": ("customer_payment", "supplier_refund", "loan_received", "pfu_reimbursement", "other_settlements"),
    "sick_leave": ("pfu_reimbursement",),
    "acquiring_terminal": ("from_acquirer",),
    "delivery_provider": ("from_delivery_service",),
    "delivery_contract": ("from_delivery_service",),
    "cash_box": ("collection",),
    "currency_account": ("currency_sale",),
    "currency_amount": ("currency_sale",),
    "loan": ("loan_received",),
    "loan_contract": ("loan_received",),
    "income_expense_item": ("other",),
    "business_line": ("other",),
}

# the kinds that need a functional option
KIND_OPTIONS = {"from_acquirer": "use_acquiring", "from_delivery_service": "use_delivery", "currency_sale": "use_multi_currency"}
KIND_OPTION_TITLES = {
    "from_acquirer": "Вид «Від еквайрера» недоступний: не ведеться облік еквайрингу",
    "from_delivery_service": "Вид «Від служби доставки» недоступний: не ведеться облік доставки",
    "currency_sale": "Вид «Продаж валюти» недоступний: не ведеться облік у валютах",
}

CONFIRM_DATE = "Перерахувати курси за новою датою?"
CONFIRM_CLEAR = "Очистити несумісні поля й рядки?"
CONFIRM_ORGANIZATION = "Рахунок, касу й договори буде очищено"


def default_cash_flow_item(kind):
    """А4: the Cash Flow Item of the operation kind; None when it does not exist."""
    from beeone_app.company.settings import get_setting
    from beeone_app.money.data.cash_flow_items import get_predefined

    constant, predefined_id = CASH_FLOW_ITEMS.get(operation_kinds.base_kind(DOCTYPE, kind) or "", (None, None))
    if not predefined_id:
        return None
    if constant and frappe.get_meta("BeeOne Settings").has_field(constant):
        value = get_setting(constant)
        if value:
            return value
    try:
        return get_predefined(predefined_id)
    except KeyError:
        pass
    # the predefined items are missing (a site installed without them): create them once, idempotently
    from beeone_app.money.install import create_cash_flow_items

    create_cash_flow_items()
    try:
        return get_predefined(predefined_id)
    except KeyError:
        return None


def kind_allowed(kind):
    from beeone_app.company.settings import get_setting

    option = KIND_OPTIONS.get(kind)
    return not option or bool(get_setting(option))


def check_kind_allowed(doc):
    kind = operation_kinds.base_kind(DOCTYPE, doc.get("operation_kind"))
    if not kind_allowed(kind):
        frappe.throw(KIND_OPTION_TITLES[kind])


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _rate_from_statement(doc):
    """Decision of the document: the rate of «currency_sale» comes from the bank statement and is kept."""
    return doc.get("operation_kind") == "currency_sale" and doc.get("statement_line") and float(doc.get("exchange_rate") or 0) > 0


def _apply_rate(doc):
    """А1: the rate of the currency on the document date (the NBU rate); a missing rate is reported at save."""
    if _rate_from_statement(doc):
        return
    found = get_rate(doc.get("currency"), _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


def _rows(doc, table="payment_details"):
    return list(doc.get(table) or [])


def _has_amounts(doc):
    return float(doc.get("document_amount") or 0) > 0 or any(float(r.get("payment_amount") or 0) > 0 for r in _rows(doc))


def _apply_account(doc):
    currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.get("bank_account") else None
    if currency:
        doc.currency = currency
    if doc.get("currency_account") and frappe.db.get_value("Bank Account", doc.currency_account, "currency") == doc.get("currency"):
        doc.currency_account = None
    _apply_rate(doc)
    _recalculate_rows(doc)


@on_create(DOCTYPE)
def on_create_bank_receipt(doc):
    doc.operation_kind = "customer_payment"
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.document_amount = 0
    doc.bank_commission = 0
    doc.organization = _user_organization()
    doc.bank_account = main_bank_account(doc.organization)
    if doc.bank_account:
        doc.currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency")
    doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    _apply_rate(doc)
    doc.cash_flow_item = default_cash_flow_item(doc.operation_kind)
    doc.business_line = main_business_line()


@on_copy(DOCTYPE)
def on_copy_bank_receipt(doc, source):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.statement_line = None
    doc.bank_document_number = None
    doc.bank_document_date = None
    _apply_rate(doc)
    _recalculate_rows(doc)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    if _has_amounts(doc):
        confirm(CONFIRM_DATE, key="recalculate_rates")
    _apply_rate(doc)
    _recalculate_rows(doc)


def _incompatible(doc, kind):
    fields = [
        name for name, kinds in KIND_FIELDS.items()
        if kind not in kinds and doc.get(name) and (name != "currency_amount" or float(doc.get(name)) != 0)
    ]
    tables = [name for name, kinds in TABLES.items() if kind not in kinds and _rows(doc, name)]
    return fields, tables


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    kind = operation_kinds.base_kind(DOCTYPE, doc.get("operation_kind"))
    check_kind_allowed(doc)
    fields, tables = _incompatible(doc, kind)
    if fields or tables:
        confirm(CONFIRM_CLEAR, key="clear_incompatible")
        for name in fields:
            doc.set(name, 0 if name == "currency_amount" else None)
        for name in tables:
            doc.set(name, [])
    item = default_cash_flow_item(kind)
    if item:
        doc.cash_flow_item = item
    operation_kinds.apply_defaults(doc)
    if kind == "other" and not doc.get("business_line"):
        doc.business_line = main_business_line()
    if kind == "pfu_reimbursement" and not doc.get("counterparty") and doc.get("organization"):
        doc.counterparty = frappe.db.get_value("Organization", doc.organization, "pfu_counterparty")
    # the rate of «currency_sale» is the bank rate: it is not overwritten here, the other kinds keep the NBU rate
    if kind != "currency_sale" and not doc.get("exchange_rate"):
        _apply_rate(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = doc.get("organization")
    foreign = [
        r for r in _rows(doc)
        if r.get("contract") and frappe.db.get_value("Counterparty Contract", r.contract, "organization") != organization
    ]
    foreign_loan = doc.get("loan_contract") and frappe.db.get_value(
        "Counterparty Contract", doc.loan_contract, "organization"
    ) != organization
    if foreign or foreign_loan or doc.get("cash_box") or doc.get("acquiring_terminal") or doc.get("currency_account"):
        confirm(CONFIRM_ORGANIZATION, key="clear_organization_fields")
    for r in foreign:
        r.contract = None
    if foreign_loan:
        doc.loan_contract = None
    for name, doctype, owner_field in (
        ("cash_box", "Cash Box", "organization"),
        ("acquiring_terminal", "Acquiring Terminal", "organization"),
        ("currency_account", "Bank Account", "owner"),
    ):
        value = doc.get(name)
        if value and frappe.db.get_value(doctype, value, owner_field) != organization:
            doc.set(name, None)
    if not (doc.get("bank_account") and frappe.db.get_value("Bank Account", doc.bank_account, "owner") == organization):
        doc.bank_account = main_bank_account(organization)
    _apply_account(doc)


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account(doc, row=None):
    _apply_account(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    """The currency is read-only: it changes only through the bank account."""
    currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.get("bank_account") else None
    if currency:
        doc.currency = currency


def _on_change_rate(doc, row=None):
    from beeone_app.company.settings import get_setting

    if doc.get("currency") and doc.currency == get_setting("accounting_currency"):
        doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    _recalculate_rows(doc, refresh_rate=False)


on_change(DOCTYPE, "exchange_rate")(_on_change_rate)
on_change(DOCTYPE, "exchange_multiplicity")(_on_change_rate)


# ---------------------------------------------------------------- choices
#
# The filters of the form; at save the platform applies them with the name of the value, so while a document is being
# saved (_action is set by Frappe only in save/submit) they answer «no restriction» and the messages are thrown by the
# checks of the document (GRO-146).


def _choice(fieldname, **kwargs):
    def decorator(fn):
        def wrapper(doc, row=None):
            return {} if getattr(doc, "_action", None) else fn(doc, row)

        wrapper.__name__ = fn.__name__
        choice(DOCTYPE, fieldname, **kwargs)(wrapper)
        return fn

    return decorator


@_choice("operation_kind")
def operation_kind_choice(doc, row=None):
    allowed = [k for k in CASH_FLOW_ITEMS if kind_allowed(k)]
    return {"name": ["in", allowed]}


@_choice("bank_account")
def bank_account_choice(doc, row=None):
    """The open accounts of the organization; an account closed by now is closed on the document date too."""
    return {"owner": doc.get("organization") or "", "is_closed": 0, "deletion_mark": 0}


@_choice("currency")
def currency_choice(doc, row=None):
    currency = frappe.db.get_value("Bank Account", doc.get("bank_account"), "currency") if doc.get("bank_account") else None
    return {"name": currency} if currency else {}


# ---------------------------------------------------------------- GRO-141: counterparty, acquiring, cash box, loan
#
# Source: docs/гроші/надходження-на-рахунок.md (Поведінка полів › Шапка › Контрагент … Договір кредиту).

COUNTERPARTY_FLAGS = {"customer_payment": "is_customer", "supplier_refund": "is_supplier"}
CONTRACT_KINDS = {"customer_payment": "with_customer", "supplier_refund": "with_supplier"}
# the catalog of contract kinds has no «Кредитний»: the loan contract is a contract of the kind «Інший» (docs, Контрагент)
LOAN_CONTRACT_KIND = "other"

MESSAGE_CP_ACCOUNT = "Рахунок не належить контрагенту"
MESSAGE_ACQUIRING = "Договір еквайрингу не відповідає рахунку"
MESSAGE_CASH_BOX_CURRENCY = "Валюта документа має збігатися з валютою каси"
MESSAGE_CURRENCY_ACCOUNT = "Рахунок продажу має бути у валюті, відмінній від валюти зарахування"
MESSAGE_LOAN_CONTRACT = "Договір не належить контрагенту / організації"
CONFIRM_ACQUIRING = "Очистити розшифровку еквайрингу?"


def _contracts(doc, kind=None):
    """Not deleted contracts of the counterparty with the organization (of the kind, when given)."""
    if not (doc.get("counterparty") and doc.get("organization")):
        return []
    filters = {"counterparty": doc.counterparty, "organization": doc.organization, "deletion_mark": 0}
    if kind:
        filters["contract_kind"] = kind
    return frappe.get_all("Counterparty Contract", filters=filters, pluck="name", limit=2)


def _single_contract(doc):
    kind = CONTRACT_KINDS.get(doc.get("operation_kind"))
    found = _contracts(doc, kind) if kind else []
    return found[0] if len(found) == 1 else None


def _open_accounts(counterparty):
    return frappe.get_all(
        "Bank Account",
        filters={"owner_type": "counterparty", "owner": counterparty, "is_closed": 0, "deletion_mark": 0},
        pluck="name",
    )


def _fill_counterparty_account(doc, contract=None):
    """The account of the contract, else the only open account of the counterparty."""
    account = None
    if contract and frappe.get_meta("Counterparty Contract").has_field("bank_account"):
        account = frappe.db.get_value("Counterparty Contract", contract, "bank_account")
    if not account:
        accounts = _open_accounts(doc.get("counterparty"))
        account = accounts[0] if len(accounts) == 1 else None
    if account:
        doc.counterparty_bank_account = account


def _fill_loan_contract(doc):
    if doc.get("operation_kind") == "loan_received" and doc.get("counterparty") and not doc.get("loan_contract"):
        found = _contracts(doc, LOAN_CONTRACT_KIND)
        if len(found) == 1:
            doc.loan_contract = found[0]
            if not doc.get("counterparty_bank_account"):
                _fill_counterparty_account(doc, doc.loan_contract)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    for detail in _rows(doc):
        detail.contract = None
    if not doc.get("counterparty"):
        return
    contract = _single_contract(doc)
    if contract:
        if not _rows(doc) and doc.get("operation_kind") in TABLES["payment_details"]:
            doc.append("payment_details", {"contract": contract})  # the only contract goes to the first row
        for detail in _rows(doc):
            detail.contract = contract
        _recalculate_rows(doc)
    account = doc.get("counterparty_bank_account")
    if account and frappe.db.get_value("Bank Account", account, "owner") != doc.counterparty:
        doc.counterparty_bank_account = None
    if not doc.get("counterparty_bank_account"):
        _fill_counterparty_account(doc, contract)
    _fill_loan_contract(doc)


def _active_terminals(doc):
    """Active acquiring contracts of the organization that settle on the account of the document."""
    if not (doc.get("organization") and doc.get("bank_account")):
        return []
    return frappe.get_all(
        "Acquiring Terminal",
        filters={"organization": doc.organization, "bank_account": doc.bank_account, "is_inactive": 0, "deletion_mark": 0},
        pluck="name",
        limit=2,
    )


def _fill_acquiring_terminal(doc):
    if doc.get("operation_kind") != "from_acquirer" or doc.get("acquiring_terminal"):
        return
    found = _active_terminals(doc)
    if len(found) == 1:
        doc.acquiring_terminal = found[0]
        doc.counterparty = frappe.db.get_value("Acquiring Terminal", found[0], "acquirer")


@on_change(DOCTYPE, "acquiring_terminal")
def on_change_acquiring_terminal(doc, row=None):
    terminal = doc.get("acquiring_terminal")
    if terminal:
        doc.counterparty = frappe.db.get_value("Acquiring Terminal", terminal, "acquirer")
    if _rows(doc, "acquiring_details"):
        confirm(CONFIRM_ACQUIRING, key="clear_acquiring_details")
        doc.set("acquiring_details", [])
    doc.bank_commission = round(sum(float(r.get("commission_amount") or 0) for r in _rows(doc, "acquiring_details")), 2)


def _check_cash_box_currency(doc):
    box = doc.get("cash_box")
    currency = frappe.db.get_value("Cash Box", box, "currency") if box else None
    if currency and doc.get("currency") and currency != doc.currency:
        frappe.throw(MESSAGE_CASH_BOX_CURRENCY)


@on_change(DOCTYPE, "cash_box")
def on_change_cash_box(doc, row=None):
    _check_cash_box_currency(doc)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind_parties(doc, row=None):
    kind = operation_kinds.base_kind(DOCTYPE, doc.get("operation_kind"))
    if kind == "collection" and not doc.get("cash_box"):
        box = main_cash_box(doc.get("organization"))
        currency = frappe.db.get_value("Cash Box", box, "currency") if box else None
        if box and (not currency or currency == doc.get("currency")):
            doc.cash_box = box
    _fill_acquiring_terminal(doc)
    _fill_loan_contract(doc)


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account_parties(doc, row=None):
    _fill_acquiring_terminal(doc)


def _sale_rate(doc):
    """Sale rate of the currency of «currency_account»: the rate of the document (bank rate of the statement) or the NBU
    rate on the document date; None when unknown."""
    if _rate_from_statement(doc):
        return float(doc.exchange_rate) / float(doc.get("exchange_multiplicity") or 1)
    currency = frappe.db.get_value("Bank Account", doc.currency_account, "currency")
    found = get_rate(currency, _date(doc))
    return found[0] / found[1] if found else None


@on_change(DOCTYPE, "currency_account")
def on_change_currency_account(doc, row=None):
    if not doc.get("currency_account"):
        return
    rate = _sale_rate(doc)
    if rate:
        doc.currency_amount = round(float(doc.get("document_amount") or 0) / rate, 2)


@_choice("counterparty")
def counterparty_choice(doc, row=None):
    kind = operation_kinds.base_kind(DOCTYPE, doc.get("operation_kind"))
    filters = {"deletion_mark": 0}
    if kind in COUNTERPARTY_FLAGS:
        filters[COUNTERPARTY_FLAGS[kind]] = 1
    elif kind == "loan_received":
        owners = frappe.get_all(
            "Counterparty Contract", filters={"contract_kind": LOAN_CONTRACT_KIND, "deletion_mark": 0}, pluck="counterparty"
        )
        filters["name"] = ["in", list(set(owners)) or [""]]
    return filters


@_choice("counterparty_bank_account", message=MESSAGE_CP_ACCOUNT)
def counterparty_bank_account_choice(doc, row=None):
    return {"owner_type": "counterparty", "owner": doc.get("counterparty") or "", "is_closed": 0, "deletion_mark": 0}


@_choice("acquiring_terminal", message=MESSAGE_ACQUIRING)
def acquiring_terminal_choice(doc, row=None):
    return {
        "organization": doc.get("organization") or "",
        "bank_account": doc.get("bank_account") or "",
        "is_inactive": 0,
        "deletion_mark": 0,
    }


@_choice("cash_box", message=MESSAGE_CASH_BOX_CURRENCY)
def cash_box_choice(doc, row=None):
    filters = {"organization": doc.get("organization") or "", "deletion_mark": 0}
    if doc.get("currency"):
        filters["currency"] = doc.currency
    return filters


@_choice("currency_account", message=MESSAGE_CURRENCY_ACCOUNT)
def currency_account_choice(doc, row=None):
    filters = {"owner": doc.get("organization") or "", "is_closed": 0, "deletion_mark": 0}
    if doc.get("currency"):
        filters["currency"] = ["!=", doc.currency]
    return filters


@_choice("loan_contract", message=MESSAGE_LOAN_CONTRACT)
def loan_contract_choice(doc, row=None):
    return {"counterparty": doc.get("counterparty") or "", "organization": doc.get("organization") or "", "deletion_mark": 0}


# ---------------------------------------------------------------- GRO-335: Кредит (позика)
#
# Source: docs/гроші/надходження-на-рахунок.md (Поле «Кредит (позика)» (`loan`)). The field is empty in the documents created
# before T-2284: it is obligatory for a new document only, the old ones stay valid.

MESSAGE_LOAN = "Кредит не належить організації або його валюта відрізняється від валюти рахунку"
MESSAGE_LOAN_MANDATORY = "Не заповнено поле „Кредит (позика)“"


def _loan_filters(doc):
    filters = {"organization": doc.get("organization") or "", "deletion_mark": 0}
    if doc.get("currency"):
        filters["currency"] = doc.currency
    return filters


def _loan_valid(doc, loan=None):
    loan = loan or doc.get("loan")
    values = frappe.db.get_value("Loan", loan, ["organization", "currency", "deletion_mark"], as_dict=True)
    if not values:
        return False
    return (
        not values.deletion_mark
        and values.organization == doc.get("organization")
        and (not doc.get("currency") or values.currency == doc.currency)
    )


def _apply_loan(doc):
    """The creditor and the contract of the loan (both read-only while the loan is filled)."""
    values = frappe.db.get_value("Loan", doc.get("loan"), ["lender", "contract"], as_dict=True) if doc.get("loan") else None
    if not values:
        return
    doc.counterparty = values.lender
    doc.loan_contract = values.contract
    account = doc.get("counterparty_bank_account")
    if account and frappe.db.get_value("Bank Account", account, "owner") != doc.counterparty:
        doc.counterparty_bank_account = None
    if not doc.get("counterparty_bank_account"):
        _fill_counterparty_account(doc, doc.get("loan_contract"))


def _fill_loan_from_statement(doc):
    """«З виписки»: the loan whose contract is the contract recognized in the line."""
    if doc.get("loan") or not doc.get("statement_line") or doc.get("operation_kind") != "loan_received":
        return
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line import get_matching_loan

    doc.loan = get_matching_loan(doc.statement_line, doc.get("organization"), doc.get("currency"))


@on_change(DOCTYPE, "loan")
def on_change_loan(doc, row=None):
    _apply_loan(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization_loan(doc, row=None):
    if doc.get("loan") and not _loan_valid(doc):
        doc.loan = None


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account_loan(doc, row=None):
    if doc.get("loan") and not _loan_valid(doc):
        doc.loan = None


@_choice("loan", message=MESSAGE_LOAN)
def loan_choice(doc, row=None):
    return _loan_filters(doc)


@totals(DOCTYPE)
def check_loan(doc):
    if doc.get("operation_kind") != "loan_received":
        doc.loan = None
        return
    _fill_loan_from_statement(doc)
    if doc.get("loan"):
        if (doc.is_new() or doc.has_value_changed("loan")) and not _loan_valid(doc):
            frappe.throw(MESSAGE_LOAN)
        _apply_loan(doc)
    elif doc.is_new():
        frappe.throw(MESSAGE_LOAN_MANDATORY, frappe.MandatoryError)


@totals(DOCTYPE)
def check_parties_header(doc):
    """Server messages of GRO-141 (the obligation by kind is GRO-146)."""
    account = doc.get("counterparty_bank_account")
    if account:
        values = frappe.db.get_value("Bank Account", account, ["owner", "owner_type"], as_dict=True)
        if values and (values.owner_type != "counterparty" or values.owner != doc.get("counterparty")):
            frappe.throw(MESSAGE_CP_ACCOUNT)
    terminal = doc.get("acquiring_terminal")
    if terminal:
        values = frappe.db.get_value("Acquiring Terminal", terminal, ["organization", "bank_account"], as_dict=True)
        if values and (values.organization != doc.get("organization") or values.bank_account != doc.get("bank_account")):
            frappe.throw(MESSAGE_ACQUIRING)
    _check_cash_box_currency(doc)
    if doc.get("currency_account"):
        currency = frappe.db.get_value("Bank Account", doc.currency_account, "currency")
        if currency == doc.get("currency"):
            frappe.throw(MESSAGE_CURRENCY_ACCOUNT)
    if doc.get("loan_contract"):
        values = frappe.db.get_value("Counterparty Contract", doc.loan_contract, ["counterparty", "organization"], as_dict=True)
        if values and (values.counterparty != doc.get("counterparty") or values.organization != doc.get("organization")):
            frappe.throw(MESSAGE_LOAN_CONTRACT)


# ---------------------------------------------------------------- GRO-142: items, amounts, bank document, statement line
#
# Source: docs/гроші/надходження-на-рахунок.md (Поведінка полів › Шапка › Стаття руху грошових коштів … Коментар; Підсумки документа).
# The copy keeps cash_flow_item, income_expense_item, business_line, document_amount, bank_commission, payment_purpose and
# comment as they are; on_copy_bank_receipt (GRO-140) clears the statement line and the bank document number and date.
# The obligation of the items by kind, the match of document_amount with the rows and the unique statement line are GRO-146.

MESSAGE_ITEM_PAYMENT = "Стаття призначена для виплат"
MESSAGE_AMOUNT_POSITIVE = "Сума документа має бути більшою за нуль"
MESSAGE_BANK_DATE = "Дата платіжного документа не може бути пізніше дати зарахування"
MESSAGE_COMMISSION = "Комісія банку не може бути більшою за суму оплат"
MESSAGE_COMMISSION_NEGATIVE = "Комісія банку не може бути від'ємною"
MESSAGE_DELETED = "Елемент „{0}“ позначено на видалення"


@_choice("cash_flow_item", message=MESSAGE_ITEM_PAYMENT)
def cash_flow_item_choice(doc, row=None):
    """The direction «Надходження» or empty (the empty direction is not a «payment»)."""
    return {"direction": ["!=", "payment"], "is_group": 0, "deletion_mark": 0}


@_choice("income_expense_item")
def income_expense_item_choice(doc, row=None):
    return {"item_kind": "income", "is_group": 0, "deletion_mark": 0}


@_choice("business_line")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


def _sum(doc, table, field):
    return round(sum(float(r.get(field) or 0) for r in _rows(doc, table)), 2)


@totals(DOCTYPE)
def calculate_totals_bank_receipt(doc):
    """Підсумки документа: document_amount and bank_commission follow the rows; the other kinds enter the amount by hand."""
    kind = operation_kinds.base_kind(DOCTYPE, doc.get("operation_kind"))
    if kind in TABLES["payment_details"]:
        doc.document_amount = _sum(doc, "payment_details", "payment_amount")
    elif kind == "from_acquirer":
        doc.document_amount = _sum(doc, "acquiring_details", "credited_amount")
    doc.bank_commission = _sum(doc, "acquiring_details", "commission_amount") if kind == "from_acquirer" else 0


@totals(DOCTYPE)
def check_amounts_bank_receipt(doc):
    """Server messages of GRO-142: the amount, the commission, the bank document date, the items."""
    # while a field is edited the amount may still be 0: it is reported at save
    if getattr(doc, "_action", None) and float(doc.get("document_amount") or 0) <= 0:
        frappe.throw(MESSAGE_AMOUNT_POSITIVE)
    commission = float(doc.get("bank_commission") or 0)
    if commission < 0:
        frappe.throw(MESSAGE_COMMISSION_NEGATIVE)
    if commission and commission > _sum(doc, "acquiring_details", "payments_amount"):
        frappe.throw(MESSAGE_COMMISSION)
    bank_date = doc.get("bank_document_date")
    if bank_date and doc.get("posting_date") and str(bank_date)[:10] > _date(doc):
        frappe.throw(MESSAGE_BANK_DATE)
    item = doc.get("cash_flow_item")
    if item and frappe.db.get_value("Cash Flow Item", item, "direction") == "payment":
        frappe.throw(MESSAGE_ITEM_PAYMENT)
    income = doc.get("income_expense_item")
    if income:
        mark, kind = frappe.db.get_value("Income Expense Item", income, ["deletion_mark", "item_kind"]) or (0, "income")
        if mark:
            frappe.throw(MESSAGE_DELETED.format(income))
        if kind != "income":
            frappe.throw(f"Стаття „{income}“ не є статтею доходів")
    line = doc.get("business_line")
    if line and frappe.db.get_value("Business Line", line, "deletion_mark"):
        frappe.throw(MESSAGE_DELETED.format(line))


# ---------------------------------------------------------------- GRO-143: payment details — number, contract, order, settlement document, invoice
#
# Source: docs/гроші/надходження-на-рахунок.md (Поведінка полів › ТЧ Розшифровка платежу › №, Договір, Замовлення,
# Документ розрахунків, Рахунок на оплату); the columns behave as in Cash Receipt (GRO-104/106/107), so its helpers are shared.
# `idx` is numbered by Frappe (unique, read-only); the visibility of the table by kind and of the columns by the options is
# the metadata of the form (bank_receipt.json, KIND_FIELDS stays as it is). The messages of the document are thrown at save only.

ROW_KINDS = TABLES["payment_details"]
MESSAGE_ROW_LINKS_CLEARED = _cr.MESSAGE_LINKS_CLEARED


def _row_kind_doc(doc):
    return doc.get("operation_kind") in ROW_KINDS


@on_change(DOCTYPE, "payment_details.contract")
def on_change_row_contract(doc, row=None):
    """The contract changes: the links of another contract are cleared, the settlement rate is recalculated."""
    if row is None:
        return
    contract = row.get("contract")
    cleared = False
    if contract:
        for link_type, link in (
            ("order_type", "order"),
            ("settlement_document_type", "settlement_document"),
            ("invoice_type", "invoice"),
        ):
            if row.get(link) and _cr._link_contract(row.get(link_type), row.get(link)) not in (None, contract):
                row.set(link, None)
                cleared = True
    if cleared:
        frappe.msgprint(MESSAGE_ROW_LINKS_CLEARED)
    _cr._settlement_type_by_contract(row)
    _recalculate_rows(doc)


@on_change(DOCTYPE, "payment_details.order")
def on_change_row_order(doc, row=None):
    """The order: the contract of the order, the amount = the balance of the plan of the payment calendar."""
    if row is None or not row.get("order"):
        return
    if not row.get("order_type"):
        row.order_type = _cr.ORDER_TYPES.get(doc.get("operation_kind"))
    _cr._fill_contract(row, _cr._link_contract(row.order_type, row.order))
    _cr._fill_amount(doc, row, _cr.order_balance(row.order))
    _recalculate_rows(doc, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.settlement_document")
def on_change_row_settlement_document(doc, row=None):
    """The settlement document: the contract, the order, the amount = the debt by the document; the type «Борг»."""
    if row is None or not row.get("settlement_document"):
        return
    document_type, document = row.get("settlement_document_type"), row.settlement_document
    _cr._fill_contract(row, _cr._link_contract(document_type, document))
    order_type, order = _cr._link_order(document_type, document)
    if order and not row.get("order"):
        row.order_type, row.order = order_type, order
    _cr._fill_amount(doc, row, _cr.settlement_document_debt(doc, document))
    row.settlement_type = "debt"
    _recalculate_rows(doc, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.invoice")
def on_change_row_invoice(doc, row=None):
    """The invoice: the contract, the order, the amount = what is left to pay by the invoice."""
    if row is None or not row.get("invoice"):
        return
    if not row.get("invoice_type"):
        row.invoice_type = _cr.INVOICE_TYPES.get(doc.get("operation_kind"))
    _cr._fill_contract(row, _cr._link_contract(row.invoice_type, row.invoice))
    order_type, order = _cr._link_order(row.invoice_type, row.invoice)
    if order and not row.get("order"):
        row.order_type, row.order = order_type, order
    _cr._fill_amount(doc, row, _cr.invoice_balance(row.invoice))
    _recalculate_rows(doc, refresh_rate=False)


@_choice("payment_details.contract")
def row_contract_choice(doc, row=None):
    """The contracts of the counterparty with the organization, of the kind of the operation."""
    kinds = _cr.CONTRACT_KINDS_BY_KIND.get(doc.get("operation_kind"))
    filters = {"counterparty": doc.get("counterparty") or "", "organization": doc.get("organization") or "", "deletion_mark": 0}
    if kinds:
        filters["contract_kind"] = ["in", list(kinds)]
    return filters


@_choice("payment_details.order")
def row_order_choice(doc, row=None):
    """Posted orders of the counterparty and of the contract of the row, not finished or cancelled."""
    doctype = _cr._row_order_type(doc, row)
    if not doctype:
        return {}
    filters = _cr._row_scope(doc, row, doctype)
    states = frappe.get_all(
        doctype.replace("Order", "Order State"), filters={"state_group": ["in", list(_cr.OPEN_STATE_GROUPS)]}, pluck="name"
    )
    filters["order_state"] = ["in", states or [""]]
    return filters


@_choice("payment_details.settlement_document")
def row_settlement_document_choice(doc, row=None):
    """The documents of the counterparty and of the contract with a debt by the register of the settlements."""
    doctype = row.get("settlement_document_type") if row else None
    if not doctype:
        return {"docstatus": 1}
    filters = _cr._row_scope(doc, row, doctype)
    filters["name"] = ["in", _cr._settlement_document_names(doc, doctype) or [""]]
    return filters


@_choice("payment_details.invoice")
def row_invoice_choice(doc, row=None):
    """Posted invoices of the counterparty and of the contract of the row with a balance above zero."""
    doctype = (row.get("invoice_type") if row else None) or _cr.INVOICE_TYPES.get(doc.get("operation_kind"))
    if not doctype:
        return {}
    filters = _cr._row_scope(doc, row, doctype)
    unpaid = frappe.db.sql(
        "select invoice from `tabInvoices for Payment Register` group by invoice having sum(amount) > 0.005"
    )
    filters["name"] = ["in", [r[0] for r in unpaid] or [""]]
    return filters


@totals(DOCTYPE)
def fill_row_contracts(doc):
    """A row without a contract gets the only contract of the counterparty; at save the empty one is reported instead."""
    if getattr(doc, "_action", None) or not _row_kind_doc(doc):
        return
    contract = _single_contract(doc)
    for row in _rows(doc):
        if contract and not row.get("contract"):
            row.contract = contract
            _cr._settlement_type_by_contract(row)


@totals(DOCTYPE)
def check_payment_details_links(doc):
    """Server messages of GRO-143, at save only: the contract, the order, the settlement document, the invoice."""
    from frappe.utils import cint

    from beeone_app.company.settings import get_setting

    if getattr(doc, "_action", None) in (None, "cancel") or not _row_kind_doc(doc):
        return
    kinds = _cr.CONTRACT_KINDS_BY_KIND[doc.operation_kind]
    use_contracts = cint(get_setting("use_contracts"))
    for row in _rows(doc):
        if use_contracts and not row.get("contract"):
            frappe.throw(f"У рядку {row.idx} не вибрано договір")
        _cr._check_row_contract(doc, row, kinds)
        if row.get("order") and row.get("order_type"):
            state = frappe.db.get_value(row.order_type, row.order, "order_state")
            if state and frappe.db.get_value(f"{row.order_type} State", state, "state_group") == "canceled":
                frappe.throw(f"Замовлення „{row.order}“ скасоване")
        _cr._check_row_order(doc, row)
        _cr._check_row_settlement_document(doc, row)
        if row.get("invoice") and row.get("invoice_type"):
            if frappe.db.get_value(row.invoice_type, row.invoice, "docstatus") != 1:
                frappe.throw(f"Рахунок „{row.invoice}“ не проведений")
        _cr._check_row_invoice(doc, row)
        if (
            row.get("contract")
            and row.get("settlement_type") == "debt"
            and not row.get("settlement_document")
            and frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_documents"
        ):
            frappe.throw(f"У рядку {row.idx} вкажіть документ розрахунків")


# ---------------------------------------------------------------- GRO-144: payment details — settlement type, rate, amounts, VAT
#
# Source: docs/гроші/надходження-на-рахунок.md (Поведінка полів › ТЧ Розшифровка платежу › Тип розрахунків, Курс розрахунків /
# Кратність, Сума розрахунків, Сума платежу, Ставка ПДВ, ПДВ; Підсумки), algorithms А2, А3, А5 of надходження-в-касу.md.
# The row maths is the one of Cash Receipt (GRO-105) and is shared: `_cr._recalculate_row` (А2, А5), `amounts.split_debt_advance` (А3).
# The messages of the document are thrown at save only; `document_amount` = Σ payment_amount is `calculate_totals_bank_receipt`.


@on_change(DOCTYPE, "payment_details.payment_amount")
def on_change_row_payment_amount(doc, row=None):
    """The payment amount: the settlement amount (А2) and the VAT (А5) follow; `document_amount` is recalculated by the totals."""
    if row is not None:
        _cr._recalculate_row(doc, row, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.settlement_rate")
def on_change_row_settlement_rate(doc, row=None):
    if row is not None:
        _cr._recalculate_row(doc, row, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.settlement_multiplicity")
def on_change_row_settlement_multiplicity(doc, row=None):
    if row is not None:
        _cr._recalculate_row(doc, row, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.settlement_amount")
def on_change_row_settlement_amount(doc, row=None):
    """А2: editable when the currencies differ (the rate is found back); with the same currency the amount is put back."""
    if row is not None:
        _cr.on_change_row_settlement_amount(doc, row)


@on_change(DOCTYPE, "payment_details.vat_rate")
def on_change_row_vat_rate(doc, row=None):
    if row is not None:
        _cr._recalculate_vat(row)


@on_change(DOCTYPE, "payment_details.vat_amount")
def on_change_row_vat_amount(doc, row=None):
    """А5: read-only, a typed value is put back."""
    if row is not None:
        _cr._recalculate_vat(row)


@on_change(DOCTYPE, "payment_details.settlement_type")
def on_change_row_settlement_type(doc, row=None):
    """«Борг» only in the mode «за договором»; «Аванс» clears the settlement document."""
    if row is not None:
        _cr.on_change_row_settlement_type(doc, row)


def split_row_by_debt(row, debt):
    """А3: the payment of the row split into [("debt", x), ("advance", y)] by the debt of the contract at the document moment.

    The settlement type of a row in the mode «за договором» is computed at posting from this split (the movements, GRO-147)."""
    from beeone_app.money import amounts

    return amounts.split_debt_advance(row.get("payment_amount"), debt)


@choice(DOCTYPE, "payment_details.vat_rate")
def row_vat_rate_choice(doc, row=None):
    """Active VAT rates only; the filter is empty at save, `check_payment_details_amounts` throws the message."""
    return {} if getattr(doc, "_action", None) else {"disabled": 0}


@totals(DOCTYPE)
def recalculate_row_vat(doc):
    """А5: the VAT of a row is derived (read-only): it always follows the payment amount and the VAT rate."""
    if _row_kind_doc(doc):
        for row in _rows(doc):
            _cr._recalculate_vat(row)


@totals(DOCTYPE)
def check_payment_details_amounts(doc):
    """Server messages of GRO-144, at save only: the amounts, the rate, the VAT rate and the VAT of every row."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import is_vat_payer

    if getattr(doc, "_action", None) in (None, "cancel") or not _row_kind_doc(doc):
        return
    payer = is_vat_payer(doc.get("organization"), doc.get("posting_date") or frappe.utils.today())
    for row in _rows(doc):
        if float(row.get("payment_amount") or 0) <= 0:
            frappe.throw(f"Сума платежу в рядку {row.idx} має бути більшою за нуль")
        if float(row.get("settlement_amount") or 0) <= 0:
            frappe.throw(f"Сума розрахунків у рядку {row.idx} має бути більшою за нуль")
        if float(row.get("settlement_rate") or 0) <= 0:
            frappe.throw(f"Курс розрахунків у рядку {row.idx} має бути більшим за нуль")
        if int(row.get("settlement_multiplicity") or 0) < 1:
            frappe.throw(f"Кратність розрахунків у рядку {row.idx} має бути не меншою за 1")
        if payer and not row.get("vat_rate"):
            frappe.throw(f"Не вибрано ставку ПДВ у рядку {row.idx}")
        if row.get("vat_rate") and frappe.db.get_value("VAT Rate", row.vat_rate, "disabled"):
            frappe.throw(f"Ставку ПДВ „{row.vat_rate}“ вимкнено")
        if not 0 <= float(row.get("vat_amount") or 0) <= float(row.get("payment_amount") or 0):
            frappe.throw(f"ПДВ у рядку {row.idx} має бути від нуля до суми платежу")


# ---------------------------------------------------------------- GRO-145: acquiring details — card operation, payments, commission, credited
#
# Source: docs/гроші/надходження-на-рахунок.md (Поведінка полів › ТЧ Розшифровка еквайрингу). `idx` is numbered by Frappe
# (unique, read-only); the table is visible for «Від еквайрера» only (KIND_FIELDS / TABLES clear it for the other kinds).
# The messages of the document are thrown at save only. The balance of a card operation is its movement in the register
# «Розрахунки з еквайрерами»: Прихід (the operation) minus Видаток (the credits of the bank receipts).

ACQUIRING_TABLE = "acquiring_details"
MESSAGE_CARD_OPERATION = "Операція „{0}“ не належить договору еквайрингу / вже зарахована"
MESSAGE_CARD_OPERATION_DUPLICATE = "Операція „{0}“ вже є в документі (рядок {1})"
MESSAGE_PAYMENTS_POSITIVE = "Сума оплат у рядку {0} має бути більшою за нуль"
MESSAGE_PAYMENTS_ABOVE_BALANCE = "Сума оплат у рядку {0} перевищує залишок розрахунків з еквайрером ({1})"
MESSAGE_COMMISSION_ABOVE_PAYMENTS = "Комісія перевищує суму оплат"
MESSAGE_NO_TERMINAL = "Не заповнено поле „Договір еквайрингу“"
MESSAGE_NOT_ACQUIRER_KIND = "Заповнення за операціями можливе лише для виду «Від еквайрера»"


def _settlement_balances(terminal, names=None):
    """{card operation: balance of the settlements with the acquirer} for the agreement; operations without movements are absent."""
    conditions, values = ["acquiring_terminal = %s"], [terminal]
    if names is not None:
        if not names:
            return {}
        conditions.append("settlement_document in %s")
        values.append(tuple(names))
    rows = frappe.db.sql(
        f"""select settlement_document, sum(amount_currency)
        from `tabAcquiring Settlements` where {' and '.join(conditions)} and settlement_document_type = 'Card Payment'
        group by settlement_document""",
        values,
    )
    return {name: float(balance or 0) for name, balance in rows}


def _terminal_rate(doc):
    """(commission percent, withheld) of the acquiring agreement of the document."""
    terminal = doc.get("acquiring_terminal")
    if not terminal:
        return 0.0, 0
    percent, withheld = frappe.db.get_value("Acquiring Terminal", terminal, ["commission_percent", "commission_withheld"]) or (0, 0)
    return float(percent or 0), int(withheld or 0)


def _commission_by_rate(doc, payments):
    percent, withheld = _terminal_rate(doc)
    return round(float(payments or 0) * percent / 100, 2) if withheld else 0.0


def _credited(row):
    return round(float(row.get("payments_amount") or 0) - float(row.get("commission_amount") or 0), 2)


def _open_card_operations(doc):
    """Posted card operations of the agreement and the organization up to the date of the document with a balance above zero."""
    if not (doc.get("acquiring_terminal") and doc.get("organization")):
        return {}
    filters = {"docstatus": 1, "acquiring_terminal": doc.acquiring_terminal, "organization": doc.organization}
    if doc.get("posting_date"):
        filters["posting_date"] = ["<=", _date(doc)]
    names = frappe.get_all("Card Payment", filters=filters, pluck="name", order_by="posting_date, posting_time, name")
    balances = _settlement_balances(doc.acquiring_terminal, names)
    return {name: balances[name] for name in names if balances.get(name, 0) > 0.005}


@on_change(DOCTYPE, "acquiring_details.card_operation")
def on_change_row_card_operation(doc, row=None):
    if row is None or not row.get("card_operation"):
        return
    amount = _settlement_balances(doc.get("acquiring_terminal"), [row.card_operation]).get(row.card_operation)
    if amount is None:
        amount = frappe.db.get_value("Card Payment", row.card_operation, "document_amount")
    row.payments_amount = round(float(amount or 0), 2)
    row.commission_amount = _commission_by_rate(doc, row.payments_amount)
    row.credited_amount = _credited(row)


@on_change(DOCTYPE, "acquiring_details.payments_amount")
def on_change_row_payments_amount(doc, row=None):
    if row is None:
        return
    row.commission_amount = _commission_by_rate(doc, row.get("payments_amount"))
    row.credited_amount = _credited(row)


@on_change(DOCTYPE, "acquiring_details.commission_amount")
def on_change_row_commission_amount(doc, row=None):
    if row is None:
        return
    row.credited_amount = _credited(row)
    doc.bank_commission = _sum(doc, ACQUIRING_TABLE, "commission_amount")


@on_change(DOCTYPE, "acquiring_details.credited_amount")
def on_change_row_credited_amount(doc, row=None):
    doc.document_amount = _sum(doc, ACQUIRING_TABLE, "credited_amount")


@_choice("acquiring_details.card_operation", message=MESSAGE_CARD_OPERATION)
def row_card_operation_choice(doc, row=None):
    """Posted operations of the agreement and the organization of the document with a balance of the settlements above zero."""
    if not doc.get("acquiring_terminal"):
        return {"name": ["in", [""]]}
    filters = {"docstatus": 1, "acquiring_terminal": doc.acquiring_terminal}
    if doc.get("organization"):
        filters["organization"] = doc.organization
    names = frappe.get_all("Card Payment", filters=filters, pluck="name")
    balances = _settlement_balances(doc.acquiring_terminal, names)
    filters["name"] = ["in", [n for n in names if balances.get(n, 0) > 0.005] or [""]]
    return filters


@totals(DOCTYPE)
def calculate_acquiring_rows(doc):
    """The credited amount of each row is payments − commission (read-only); an empty commission of a new row follows the rate."""
    if doc.get("operation_kind") != "from_acquirer":
        return
    for row in _rows(doc, ACQUIRING_TABLE):
        row.credited_amount = _credited(row)


@totals(DOCTYPE)
def check_acquiring_details(doc):
    """Server messages of GRO-145, at save only: the operation, the amounts, the commission."""
    if getattr(doc, "_action", None) in (None, "cancel") or doc.get("operation_kind") != "from_acquirer":
        return
    balances = _settlement_balances(doc.get("acquiring_terminal")) if doc.get("acquiring_terminal") else {}
    seen = {}
    for row in _rows(doc, ACQUIRING_TABLE):
        operation = row.get("card_operation")
        if operation:
            if operation in seen:
                frappe.throw(MESSAGE_CARD_OPERATION_DUPLICATE.format(operation, row.idx))
            seen[operation] = row.idx
            terminal, organization, status = frappe.db.get_value(
                "Card Payment", operation, ["acquiring_terminal", "organization", "docstatus"]
            ) or (None, None, 0)
            if (
                status != 1
                or terminal != doc.get("acquiring_terminal")
                or (doc.get("organization") and organization != doc.organization)
                or (doc.docstatus == 0 and balances.get(operation, 0) <= 0.005)
            ):
                frappe.throw(MESSAGE_CARD_OPERATION.format(operation))
        payments = float(row.get("payments_amount") or 0)
        commission = float(row.get("commission_amount") or 0)
        if payments <= 0:
            frappe.throw(MESSAGE_PAYMENTS_POSITIVE.format(row.idx))
        if operation and doc.docstatus == 0 and payments > balances.get(operation, 0) + 0.005:
            frappe.throw(MESSAGE_PAYMENTS_ABOVE_BALANCE.format(row.idx, round(balances.get(operation, 0), 2)))
        if commission < 0 or commission > payments:
            frappe.throw(MESSAGE_COMMISSION_ABOVE_PAYMENTS)
        if _credited(row) < 0:
            frappe.throw(MESSAGE_COMMISSION_ABOVE_PAYMENTS)


@frappe.whitelist()
def fill_by_card_operations(doc):
    """«Заповнити за операціями»: adds the posted card operations of the agreement up to the date of the document with a balance above zero.

    The operations already in the table are not added again; the result is the document as a dict for the form.
    """
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc(doc)
    frappe.has_permission(DOCTYPE, "read", throw=True)
    if doc.get("operation_kind") != "from_acquirer":
        frappe.throw(MESSAGE_NOT_ACQUIRER_KIND)
    if not doc.get("acquiring_terminal"):
        frappe.throw(MESSAGE_NO_TERMINAL)
    present = {r.get("card_operation") for r in _rows(doc, ACQUIRING_TABLE)}
    for operation, balance in _open_card_operations(doc).items():
        if operation in present:
            continue
        payments = round(balance, 2)
        commission = _commission_by_rate(doc, payments)
        doc.append(
            ACQUIRING_TABLE,
            {"card_operation": operation, "payments_amount": payments, "commission_amount": commission, "credited_amount": round(payments - commission, 2)},
        )
    calculate_totals_bank_receipt(doc)
    return doc.as_dict()


# GRO-337: kind «Інші розрахунки з контрагентами» (ledger_account, other_contract)
from beeone_app.money import settlement_account  # noqa: E402

settlement_account.register(DOCTYPE)

# T-2596: kind «Відшкодування від ПФУ» — the sick leave (the claim of the Pension Fund) it pays
from beeone_app.payroll import pfu_settlements  # noqa: E402

_choice("sick_leave")(pfu_settlements.sick_leave_choice)
on_change(DOCTYPE, "sick_leave")(pfu_settlements.on_change_sick_leave)
