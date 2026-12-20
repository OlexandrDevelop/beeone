# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Bank Payment: behaviour of the header — creation, copy, date, kind, organization, bank account, currency, rate (GRO-160),
counterparty and purpose (GRO-161), fields of the kinds and the amount (GRO-162), the tax rows (GRO-164).

Source: docs/гроші/списання-з-рахунку.md (Поведінка полів › Шапка), docs/гроші/надходження-в-касу.md#алгоритми (А1, А2).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.money import amounts
from beeone_app.money.doctype.cash_payment import cash_payment_form as cash
from beeone_app.money.doctype.cash_payment.cash_payment_form import _recalculate_rows, get_rate

DOCTYPE = "Bank Payment"
TABLES = {"payment_details": ("supplier_payment", "customer_refund"), "taxes": ("tax_payment",)}

# operation kind -> predefined id of the Cash Flow Item
CASH_FLOW_ITEMS = {
    "supplier_payment": "supplier_payments",
    "customer_refund": "customer_refunds",
    "tax_payment": "taxes",
    "payroll": "payroll",
    "cash_withdrawal": "transfer",
    "currency_exchange": "currency_exchange",
    "loan_repayment": "loans",
    "other": "other_payments",
}

# fields that belong to some kinds only
KIND_FIELDS = {
    "payroll_sheet": ("payroll",),
    "counterparty": ("supplier_payment", "customer_refund", "loan_repayment", "other_settlements"),
    "counterparty_bank_account": ("supplier_payment", "customer_refund", "loan_repayment", "other_settlements"),
    "cash_box": ("cash_withdrawal",),
    "currency_deal_kind": ("currency_exchange",),
    "currency_account": ("currency_exchange",),
    "received_amount": ("currency_exchange",),
    "loan": ("loan_repayment",),
    "loan_contract": ("loan_repayment",),
    "interest_amount": ("loan_repayment",),
}

CONFIRM_DATE = "Перерахувати курси?"
CONFIRM_CLEAR = "Очистити несумісні поля й рядки?"
CONFIRM_ORGANIZATION = "Рахунок, касу й договори буде очищено"


def default_cash_flow_item(kind):
    """The predefined Cash Flow Item of the operation kind; None when it does not exist."""
    from beeone_app.money.data.cash_flow_items import get_predefined

    predefined_id = CASH_FLOW_ITEMS.get(kind or "")
    if not predefined_id:
        return None
    try:
        return get_predefined(predefined_id)
    except KeyError:
        pass
    from beeone_app.money.install import create_cash_flow_items

    create_cash_flow_items()
    try:
        return get_predefined(predefined_id)
    except KeyError:
        return None


def check_kind_allowed(doc):
    """The kinds «payroll» and «currency_exchange» need the functional options."""
    from beeone_app.company.settings import get_setting

    kind = doc.get("operation_kind")
    if kind == "payroll" and not get_setting("use_payroll"):
        frappe.throw("Вид «Виплата зарплати» недоступний: не ведеться облік зарплати")
    if kind == "currency_exchange" and not get_setting("use_multi_currency"):
        frappe.throw("Вид «Купівля або продаж валюти» недоступний: не ведеться облік у валютах")


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _apply_rate(doc):
    found = get_rate(doc.get("currency"), _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


def _rows(doc, table="payment_details"):
    return list(doc.get(table) or [])


def _has_amounts(doc):
    return float(doc.get("document_amount") or 0) > 0 or any(float(r.get("payment_amount") or 0) > 0 for r in _rows(doc))


def _user_organization():
    from beeone_app.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def main_bank_account(organization):
    """The user's own account when it is an open account of the organization, else the only open account."""
    if not organization:
        return None
    accounts = frappe.get_all(
        "Bank Account", filters={"owner": organization, "is_closed": 0, "deletion_mark": 0}, pluck="name"
    )
    own = frappe.db.get_value("User Default", {"user": frappe.session.user}, "bank_account")
    if own in accounts:
        return own
    return accounts[0] if len(accounts) == 1 else None


def _apply_account(doc):
    currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.get("bank_account") else None
    if currency:
        doc.currency = currency
    if doc.get("currency_account") and frappe.db.get_value("Bank Account", doc.currency_account, "currency") == doc.get("currency"):
        doc.currency_account = None
    _apply_rate(doc)
    _recalculate_rows(doc)


@on_create(DOCTYPE)
def on_create_bank_payment(doc):
    doc.operation_kind = "supplier_payment"
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.document_amount = 0
    doc.organization = _user_organization()
    doc.bank_account = main_bank_account(doc.organization)
    if doc.bank_account:
        doc.currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency")
    _apply_rate(doc)
    doc.cash_flow_item = default_cash_flow_item(doc.operation_kind)


@on_copy(DOCTYPE)
def on_copy_bank_payment(doc, source):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.statement_line = None
    doc.set("payment_order", None)  # a copy is not tied to the order of the original (GRO-161)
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
        if kind not in kinds and doc.get(name) and (name != "interest_amount" or float(doc.get(name)) != 0)
    ]
    tables = [name for name, kinds in TABLES.items() if kind not in kinds and _rows(doc, name)]
    return fields, tables


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    kind = doc.get("operation_kind")
    check_kind_allowed(doc)
    fields, tables = _incompatible(doc, kind)
    if fields or tables:
        confirm(CONFIRM_CLEAR, key="clear_incompatible")
        for name in fields:
            doc.set(name, 0 if name == "interest_amount" else None)
        for name in tables:
            doc.set(name, [])
    item = default_cash_flow_item(kind)
    if item:
        doc.cash_flow_item = item
    if kind == "currency_exchange" and not doc.get("currency_deal_kind"):
        doc.currency_deal_kind = "buy"
    if kind in TABLES["payment_details"]:
        doc.document_amount = sum(float(r.get("payment_amount") or 0) for r in _rows(doc))
    _fill_kind_fields(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = doc.get("organization")
    foreign = [
        r for r in _rows(doc)
        if r.get("contract") and frappe.db.get_value("Counterparty Contract", r.contract, "organization") != organization
    ]
    if foreign or doc.get("loan_contract") or doc.get("cash_box") or doc.get("payroll_sheet"):
        confirm(CONFIRM_ORGANIZATION, key="clear_organization_fields")
    for r in foreign:
        r.contract = None
    doc.loan_contract = None
    doc.cash_box = None
    if doc.get("payroll_sheet") and frappe.db.get_value("Payroll Statement", doc.payroll_sheet, "organization") != organization:
        doc.payroll_sheet = None
    if doc.get("currency_account") and frappe.db.get_value("Bank Account", doc.currency_account, "owner") != organization:
        doc.currency_account = None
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


# ---------------------------------------------------------------- GRO-161: counterparty, payment order, purpose

# operation kind -> flag of the counterparty (the creditor of a loan is a counterparty marked «Інше»)
COUNTERPARTY_FLAGS = {"supplier_payment": "is_supplier", "customer_refund": "is_customer", "loan_repayment": "is_other_party"}
CONTRACT_KINDS = {"supplier_payment": "with_supplier", "customer_refund": "with_customer"}
PURPOSE_PREFIX = "Оплата за"


def _single_contract(doc):
    kind = CONTRACT_KINDS.get(doc.get("operation_kind"))
    if not (doc.get("counterparty") and doc.get("organization") and kind):
        return None
    found = frappe.get_all(
        "Counterparty Contract",
        filters={"counterparty": doc.counterparty, "organization": doc.organization, "contract_kind": kind, "deletion_mark": 0},
        pluck="name",
        limit=2,
    )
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


def purpose_from_template(doc):
    """«Оплата за {документ}, у т.ч. ПДВ {сума}» from the first row with a document; else None."""
    rows = _rows(doc)
    for row in rows:
        document = row.get("invoice") or row.get("settlement_document") or row.get("order")
        if not document:
            continue
        label = row.get("invoice_type") or row.get("settlement_document_type") or row.get("order_type")
        text = f"{PURPOSE_PREFIX} {frappe._(label) if label else ''} {document}".replace("  ", " ")
        vat = sum(float(r.get("vat_amount") or 0) for r in rows)
        return f"{text}, у т.ч. ПДВ {vat:.2f}" if vat > 0 else text
    return None


def _fill_purpose(doc):
    """Fills an empty purpose: the template, then the default purpose of the account."""
    if doc.get("payment_purpose"):
        return
    purpose = purpose_from_template(doc)
    if not purpose and doc.get("bank_account"):
        purpose = frappe.db.get_value("Bank Account", doc.bank_account, "payment_purpose_default")
    if purpose:
        doc.payment_purpose = purpose[:250]


def _fill_from_payment_order(doc):
    order = doc.get("payment_order")
    if not order:
        return
    values = frappe.db.get_value(
        "Payment Order", order, ["posting_date", "counterparty", "counterparty_bank_account", "payment_purpose"], as_dict=True
    )
    if not values:
        return
    digits = "".join(c for c in order if c.isdigit()).lstrip("0")
    doc.bank_document_number = (digits if digits and not order.isdigit() else order)[:20]
    doc.bank_document_date = values.posting_date
    if values.counterparty_bank_account:
        doc.counterparty_bank_account = values.counterparty_bank_account
    if not doc.get("counterparty") and values.counterparty:
        doc.counterparty = values.counterparty
    if not doc.get("payment_purpose") and values.payment_purpose:
        doc.payment_purpose = values.payment_purpose[:250]


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    for detail in _rows(doc):
        detail.contract = None
    if doc.get("loan_contract") and frappe.db.get_value("Counterparty Contract", doc.loan_contract, "counterparty") != doc.get("counterparty"):
        doc.loan_contract = None
    if not doc.get("counterparty"):
        return
    contract = _single_contract(doc)
    if contract:
        if not _rows(doc) and doc.get("operation_kind") in TABLES["payment_details"]:
            doc.append("payment_details", {"contract": contract})  # the only contract goes to the first row
        for detail in _rows(doc):
            detail.contract = contract
        _recalculate_rows(doc)
    if doc.get("counterparty_bank_account") and frappe.db.get_value(
        "Bank Account", doc.counterparty_bank_account, "owner"
    ) != doc.counterparty:
        doc.counterparty_bank_account = None
    _fill_counterparty_account(doc, contract)
    _fill_purpose(doc)
    _fill_loan_contract(doc)


@on_change(DOCTYPE, "payment_order")
def on_change_payment_order(doc, row=None):
    _fill_from_payment_order(doc)


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account_purpose(doc, row=None):
    _fill_purpose(doc)


def payment_order_mismatch(doc):
    """The warning text when the amount or the counterparty differs from the payment order; None when they agree."""
    if not doc.get("payment_order"):
        return None
    order = frappe.db.get_value("Payment Order", doc.payment_order, ["document_amount", "counterparty"], as_dict=True)
    if not order:
        return None
    if abs(float(order.document_amount or 0) - float(doc.get("document_amount") or 0)) > 0.005:
        return f"Сума списання не збігається із сумою платіжного доручення {doc.payment_order}"
    if order.counterparty and doc.get("counterparty") and order.counterparty != doc.counterparty:
        return f"Контрагент не збігається з контрагентом платіжного доручення {doc.payment_order}"
    return None


# ---------------------------------------------------------------- GRO-335: Кредит (позика)
#
# Source: docs/гроші/списання-з-рахунку.md (Поле «Кредит (позика)» (`loan`)). The field is empty in the documents created
# before T-2284: it is obligatory for a new document only, the old ones stay valid.

MESSAGE_LOAN = "Кредит не належить організації або його валюта відрізняється від валюти рахунку"
MESSAGE_LOAN_MANDATORY = "Не заповнено поле „Кредит (позика)“"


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
    if doc.get("loan") or not doc.get("statement_line") or doc.get("operation_kind") != "loan_repayment":
        return
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line import get_matching_loan

    doc.loan = get_matching_loan(doc.statement_line, doc.get("organization"), doc.get("currency"))


@on_change(DOCTYPE, "loan")
def on_change_loan(doc, row=None):
    _apply_loan(doc)


def _drop_invalid_loan(doc, row=None):
    if doc.get("loan") and not _loan_valid(doc):
        doc.loan = None


on_change(DOCTYPE, "organization")(_drop_invalid_loan)
on_change(DOCTYPE, "bank_account")(_drop_invalid_loan)


@choice(DOCTYPE, "loan", message=MESSAGE_LOAN)
def loan_choice(doc, row=None):
    filters = {"organization": doc.get("organization") or "", "deletion_mark": 0}
    if doc.get("currency"):
        filters["currency"] = doc.currency
    return filters


def check_loan(doc):
    if doc.get("operation_kind") != "loan_repayment":
        doc.loan = None
        return
    _fill_loan_from_statement(doc)
    if doc.get("loan"):
        if (doc.is_new() or doc.has_value_changed("loan")) and not _loan_valid(doc):
            frappe.throw(MESSAGE_LOAN)
        _apply_loan(doc)
    elif doc.is_new():
        frappe.throw(MESSAGE_LOAN_MANDATORY, frappe.MandatoryError)


def check_counterparty_fields(doc):
    """Server checks of GRO-161: counterparty, its account, payment order, payment document, purpose, statement line."""
    kind = doc.get("operation_kind")
    check_loan(doc)  # GRO-335: before the counterparty, which the loan sets
    if kind not in KIND_FIELDS["counterparty"]:
        doc.counterparty = None
        doc.counterparty_bank_account = None
    elif not doc.get("counterparty") and not (kind == "other_settlements" and frappe.flags.get("in_migration_utp")):
        # платіж з 1С «Прочее списание» без контрагента (поповнення електронного рахунку ПДВ, погашення кредиту банку) —
        # як у 1С і в перенесених раніше документах
        frappe.throw("Не заповнено поле „Контрагент“", frappe.MandatoryError)
    if doc.get("counterparty"):
        flag = COUNTERPARTY_FLAGS.get(kind)
        values = frappe.db.get_value("Counterparty", doc.counterparty, ["is_group"] + ([flag] if flag else []), as_dict=True)
        if values:
            if values.is_group:
                frappe.throw(f"„{doc.counterparty}“ — група, вибрати можна лише елемент")
            if flag and not values.get(flag):
                sign = {"is_supplier": "Постачальник", "is_customer": "Покупець", "is_other_party": "Інше"}[flag]
                frappe.throw(f"Контрагент „{doc.counterparty}“ не має ознаки „{sign}“")
    if doc.get("counterparty_bank_account"):
        account = frappe.db.get_value(
            "Bank Account", doc.counterparty_bank_account, ["owner", "owner_type", "is_closed"], as_dict=True
        )
        if account:
            if account.owner_type != "counterparty" or account.owner != doc.get("counterparty"):
                frappe.throw("Рахунок не належить контрагенту")
            if account.is_closed and (doc.is_new() or doc.has_value_changed("counterparty_bank_account")):
                frappe.throw("Рахунок контрагента закрито")
    check_payment_details(doc)
    _check_payment_order(doc)
    _check_bank_document_date(doc)
    if not (doc.get("payment_purpose") or "").strip():
        frappe.throw("Не заповнено поле „Призначення платежу“", frappe.MandatoryError)
    _check_statement_line(doc)
    check_kind_fields(doc)  # GRO-162


def _check_payment_order(doc):
    if not doc.is_new():
        before = doc.get_doc_before_save()
        if before is not None and before.get("payment_order") != doc.get("payment_order"):
            doc.payment_order = before.get("payment_order")  # not changed by hand
    order = doc.get("payment_order")
    if not order:
        return
    values = frappe.db.get_value("Payment Order", order, ["organization", "bank_account"], as_dict=True)
    if values and (values.organization != doc.get("organization") or values.bank_account != doc.get("bank_account")):
        frappe.throw(f"Платіжне доручення {order} належить іншій організації або рахунку")
    if frappe.db.exists("Bank Payment", {"payment_order": order, "name": ("!=", doc.name), "docstatus": ("<", 2)}):
        frappe.throw(f"Платіжне доручення {order} вже використано")
    warning = payment_order_mismatch(doc)
    if warning:
        frappe.msgprint(warning, indicator="orange")


def _check_bank_document_date(doc):
    date = doc.get("bank_document_date")
    if date and str(date)[:10] > _date(doc):
        frappe.throw("Дата платіжного документа не може бути пізніше дати списання")


def _check_statement_line(doc):
    line = doc.get("statement_line")
    if not line:
        return
    for doctype in ("Bank Payment", "Bank Receipt"):
        if not frappe.get_meta(doctype).has_field("statement_line"):
            continue
        used = frappe.db.get_value(
            doctype, {"statement_line": line, "name": ("!=", doc.name), "docstatus": ("<", 2)}, "name"
        )
        if used:
            frappe.throw(f"Рядок виписки вже використано документом {used}")


# ---------------------------------------------------------------- GRO-163: table «Розшифровка платежу»
# The columns behave as in Cash Payment (GRO-123, GRO-124): the handlers of that form are shared, the document
# currency is the currency of the bank account. Source: docs/гроші/списання-з-рахунку.md#тч-розшифровка-платежу.

ROW_HANDLERS = (
    "contract", "order", "settlement_document", "invoice", "settlement_type", "payment_amount",
    "settlement_rate", "settlement_multiplicity", "settlement_amount", "vat_rate", "vat_amount",
)
for _column in ROW_HANDLERS:
    on_change(DOCTYPE, f"payment_details.{_column}")(getattr(cash, f"on_change_row_{_column}"))

OPEN_APPROVAL_STATE = "approved"


def payment_request_balance(request):
    """What is left to pay by the request: its amount minus what is already paid."""
    values = frappe.db.get_value("Payment Request", request, ["document_amount", "paid_amount"], as_dict=True)
    return round(float(values.document_amount or 0) - float(values.paid_amount or 0), 2) if values else 0.0


@frappe.whitelist()
def fill_by_requests(doc):
    """Command «Заповнити за заявками»: a row for each approved request of the organization (and the counterparty, when
    it is set) with a balance, the amount being the balance; a request that already has a row is not added twice."""
    if isinstance(doc, str):
        doc = frappe.get_doc(frappe.parse_json(doc))
    present = {row.get("payment_request") for row in _rows(doc)}
    filters = {"organization": doc.get("organization"), "approval_state": OPEN_APPROVAL_STATE, "deletion_mark": 0, "docstatus": ["!=", 2]}
    if doc.get("counterparty"):
        filters["counterparty"] = doc.counterparty
    for request in frappe.get_all("Payment Request", filters=filters, pluck="name", order_by="posting_date, creation"):
        if request in present or payment_request_balance(request) <= 0:
            continue
        row = doc.append("payment_details", {"payment_request": request})
        on_change_row_payment_request(doc, row)
        present.add(request)
    for position, row in enumerate(_rows(doc), start=1):
        row.idx = position
    return doc


@on_change(DOCTYPE, "payment_details.payment_request")
def on_change_row_payment_request(doc, row=None):
    """The request gives the counterparty, the contract and the balance as the amount."""
    if row is None or not row.get("payment_request"):
        return
    values = frappe.db.get_value("Payment Request", row.payment_request, ["counterparty", "contract"], as_dict=True)
    if values:
        if values.counterparty and not doc.get("counterparty"):
            doc.counterparty = values.counterparty
        if values.contract and not row.get("contract"):
            row.contract = values.contract
            cash.settlement_type_by_contract(row)
    cash._fill_amount(row, payment_request_balance(row.payment_request))
    cash._fill_vat_rate(doc, row)
    _recalculate_rows(doc, refresh_rate=False)


@totals(DOCTYPE)
def calculate_totals(doc):
    """А5: the VAT of a row follows its amount and rate; `document_amount` = Σ `payment_amount`; `idx` is 1..n."""
    rows = _rows(doc)
    for position, row in enumerate(rows, start=1):
        row.idx = position
        cash._recalculate_vat(row)
    if doc.get("operation_kind") in TABLES["payment_details"]:
        doc.document_amount = round(sum(float(row.get("payment_amount") or 0) for row in rows), 2)
    if doc.get("operation_kind") in TABLES["taxes"]:
        tax_rows = _rows(doc, "taxes")
        for position, row in enumerate(tax_rows, start=1):
            row.idx = position
        doc.document_amount = round(sum(float(row.get("amount") or 0) for row in tax_rows), 2)


# ---- choices of the columns (the filters are applied by the form; at save the server checks do the work)


def _saving(doc):
    return bool(getattr(doc, "_action", None))


def _row_choice(fieldname, message=None):
    def decorator(fn):
        def wrapper(doc, row=None):
            return {} if _saving(doc) else fn(doc, row)

        wrapper.__name__ = fn.__name__
        choice(DOCTYPE, fieldname, message=message)(wrapper)
        return fn

    return decorator


def _row_scope(doc, row, doctype):
    filters = {"docstatus": 1}
    meta = frappe.get_meta(doctype)
    if doc.get("counterparty") and meta.has_field("counterparty"):
        filters["counterparty"] = doc.counterparty
    if row and row.get("contract") and meta.has_field("contract"):
        filters["contract"] = row.contract
    return filters


@_row_choice("payment_details.contract", "Договір „{значення}“ не належить контрагенту / організації / виду операції")
def row_contract_choice(doc, row=None):
    filters = {"counterparty": doc.get("counterparty") or "", "organization": doc.get("organization") or "", "deletion_mark": 0}
    kind = CONTRACT_KINDS.get(doc.get("operation_kind"))
    if kind:
        filters["contract_kind"] = kind
    return filters


@_row_choice("payment_details.order")
def row_order_choice(doc, row=None):
    doctype = (row.get("order_type") if row else None) or cash.ORDER_TYPES.get(doc.get("operation_kind"))
    if not doctype:
        return {}
    filters = _row_scope(doc, row, doctype)
    states = frappe.get_all(doctype + " State", filters={"state_group": ["!=", "canceled"]}, pluck="name")
    filters["order_state"] = ["in", states or [""]]
    return filters


@_row_choice("payment_details.settlement_document")
def row_settlement_document_choice(doc, row=None):
    doctype = row.get("settlement_document_type") if row else None
    if not doctype:
        return {"docstatus": 1}
    register = cash.SETTLEMENT_REGISTERS.get(doc.get("operation_kind"))
    indebted = frappe.db.sql(
        f"""select settlement_document from `tab{register}` where settlement_document_type = %s
        and settlement_type = 'debt' group by settlement_document having abs(sum(amount_currency)) > 0.005""",
        (doctype,),
    ) if register else []
    filters = _row_scope(doc, row, doctype)
    filters["name"] = ["in", [r[0] for r in indebted] or [""]]
    return filters


@_row_choice("payment_details.invoice")
def row_invoice_choice(doc, row=None):
    doctype = (row.get("invoice_type") if row else None) or cash.INVOICE_TYPES.get(doc.get("operation_kind"))
    if not doctype:
        return {}
    filters = _row_scope(doc, row, doctype)
    unpaid = frappe.db.sql("select invoice from `tabInvoices for Payment Register` group by invoice having sum(amount) > 0.005")
    filters["name"] = ["in", [r[0] for r in unpaid] or [""]]
    return filters


@_row_choice("payment_details.payment_request", "Заявка „{значення}“ не погоджена")
def row_payment_request_choice(doc, row=None):
    filters = {"approval_state": OPEN_APPROVAL_STATE, "organization": doc.get("organization") or ""}
    if doc.get("counterparty"):
        filters["counterparty"] = doc.counterparty
    open_requests = frappe.db.sql("select name from `tabPayment Request` where document_amount - paid_amount > 0.005")
    filters["name"] = ["in", [r[0] for r in open_requests] or [""]]
    return filters


@_row_choice("payment_details.vat_rate", "Ставку ПДВ вимкнено")
def row_vat_rate_choice(doc, row=None):
    return {"disabled": 0}


# ---- server checks and А3


def _posted_before(doc):
    before = doc.get_doc_before_save() if not doc.is_new() else None
    return before is not None and before.get("docstatus") == 1


def split_debt_and_advance(doc):
    """А3: in the mode «за договором» a supplier payment pays the debt of the contract first, the rest is an advance.

    A row above the debt is split into a «Борг» row and an «Аванс» row right after it."""
    if doc.get("operation_kind") != "supplier_payment" or _posted_before(doc):
        return
    debts = {}
    for row in _rows(doc):
        if row.get("settlement_type") != "debt" or row.get("settlement_document") or not row.get("contract"):
            continue
        if frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") != "by_contract":
            continue
        if row.contract not in debts:
            debts[row.contract] = float(
                frappe.db.sql(
                    "select coalesce(sum(amount_currency), 0) from `tabSupplier Settlements` "
                    "where contract = %s and settlement_type = 'debt'", (row.contract,)
                )[0][0] or 0
            )
        parts = amounts.split_debt_advance(row.get("payment_amount"), debts[row.contract])
        debts[row.contract] = max(debts[row.contract] - float(sum(a for k, a in parts if k == "debt")), 0)
        if len(parts) != 2:
            if parts and parts[0][0] == "advance":
                row.settlement_type = "advance"
            continue
        debt_part, advance_part = float(parts[0][1]), float(parts[1][1])
        extra = doc.append("payment_details", {
            field: row.get(field)
            for field in (
                "contract", "order_type", "order", "invoice_type", "invoice", "payment_request",
                "settlement_rate", "settlement_multiplicity", "vat_rate",
            )
        })
        extra.payment_amount = advance_part
        row.payment_amount = debt_part
        cash._recalculate_row(doc, row, refresh_rate=False)
        cash._recalculate_row(doc, extra, refresh_rate=False)
        extra.settlement_type = "advance"
        doc.payment_details.remove(extra)
        doc.payment_details.insert(row.idx, extra)
    calculate_totals(doc)


def check_payment_details(doc):
    """Server checks of the table: rows of the contract, documents, amounts, VAT, payment requests (GRO-163)."""
    from beeone_app.money.doctype.cash_payment.cash_payment import CashPayment

    if doc.get("operation_kind") not in TABLES["payment_details"]:
        doc.set("payment_details", [])
        return
    CashPayment.check_rows(doc)
    split_debt_and_advance(doc)
    CashPayment.check_row_documents(doc)
    CashPayment.check_amounts(doc)
    _check_payment_requests(doc)


def _check_payment_requests(doc):
    asked = {}
    for row in _rows(doc):
        if row.get("payment_request"):
            asked[row.payment_request] = asked.get(row.payment_request, 0) + float(row.get("payment_amount") or 0)
    if not asked or _posted_before(doc):
        return
    for request, amount in asked.items():
        if frappe.db.get_value("Payment Request", request, "approval_state") != OPEN_APPROVAL_STATE:
            frappe.throw(f"Заявка „{request}“ не погоджена")
        if amount > payment_request_balance(request) + 0.005:
            frappe.throw("Сума перевищує залишок за заявкою")


# ---------------------------------------------------------------- GRO-162: fields of the kinds, items, amount
# Source: docs/гроші/списання-з-рахунку.md (Поведінка полів › Шапка › Відомість … Сума документа).

PAYROLL_STATES = ("approved", "partially_paid")
LOAN_CONTRACT_KIND = "other"  # the contract kind «Кредитний» of the docs is the value «Інший» of Counterparty Contract
TABLE_KINDS = ("supplier_payment", "customer_refund", "tax_payment")
LOAN_INTEREST_PREDEFINED_ID = "loan_interest"

MESSAGE_PAYROLL_SHEET = "Відомість не підходить: потрібна затверджена відомість організації з безготівковою виплатою і залишком"
MESSAGE_CASH_BOX = "Валюта каси має збігатися з валютою рахунку"
MESSAGE_CURRENCY_ACCOUNT = "Рахунок у валюті має бути у валюті, відмінній від валюти списання"
MESSAGE_INTEREST = "Відсотки не можуть перевищувати суму документа"
MESSAGE_PAYROLL_BALANCE = "Сума перевищує залишок до виплати за відомістю"

LABELS = {
    "payroll_sheet": "Відомість",
    "cash_box": "Каса (куди знято)",
    "currency_deal_kind": "Операція з валютою",
    "currency_account": "Рахунок у валюті",
    "received_amount": "Зараховано (куплено / отримано)",
    "loan_contract": "Договір кредиту",
    "cash_flow_item": "Стаття руху грошових коштів",
    "income_expense_item": "Стаття доходів і витрат",
    "business_line": "Напрям діяльності",
}
KIND_MANDATORY = {
    "payroll_sheet": ("payroll",),
    "cash_box": ("cash_withdrawal",),
    "currency_deal_kind": ("currency_exchange",),
    "currency_account": ("currency_exchange",),
    "loan_contract": ("loan_repayment",),
}


def _interest(doc):
    return round(float(doc.get("interest_amount") or 0), 2) if doc.get("operation_kind") == "loan_repayment" else 0.0


def items_required(doc):
    """The income/expense item and the business line are needed for «Інше» and for a loan with interest."""
    return doc.get("operation_kind") == "other" or _interest(doc) > 0


def loan_body(doc):
    """The part of a loan repayment that repays the loan itself: the amount minus the interest."""
    return round(float(doc.get("document_amount") or 0) - _interest(doc), 2)


def payroll_sheet_balance(sheet):
    from beeone_app.payroll.statement_payments import payout_rows

    return round(sum(r['amount'] for r in payout_rows(sheet)), 2)


def _fill_loan_contract(doc):
    """The only contract of the counterparty and the organization of the loan kind."""
    if doc.get("operation_kind") != "loan_repayment" or doc.get("loan_contract"):
        return
    if not (doc.get("counterparty") and doc.get("organization")):
        return
    found = frappe.get_all(
        "Counterparty Contract",
        filters={
            "counterparty": doc.counterparty, "organization": doc.organization,
            "contract_kind": LOAN_CONTRACT_KIND, "deletion_mark": 0,
        },
        pluck="name",
        limit=2,
    )
    if len(found) == 1:
        doc.loan_contract = found[0]


def _main_cash_box(doc):
    from beeone_app.money.doctype.cash_payment.cash_payment_form import main_cash_box

    box = main_cash_box(doc.get("organization"))
    if box and doc.get("currency") and frappe.db.get_value("Cash Box", box, "currency") != doc.currency:
        return None
    return box


def _fill_items(doc):
    """The business line is the main one; the item of the interest is the predefined «Відсотки за кредитом»."""
    if not items_required(doc):
        return
    if not doc.get("business_line"):
        doc.business_line = cash.main_business_line()
    if not doc.get("income_expense_item") and _interest(doc) > 0:
        doc.income_expense_item = frappe.db.get_value(
            "Income Expense Item", {"predefined_id": LOAN_INTEREST_PREDEFINED_ID, "deletion_mark": 0}
        )


def _fill_kind_fields(doc):
    kind = doc.get("operation_kind")
    if kind == "cash_withdrawal" and not doc.get("cash_box"):
        doc.cash_box = _main_cash_box(doc)
    if kind == "loan_repayment":
        _fill_loan_contract(doc)
    _fill_items(doc)


@on_change(DOCTYPE, "payroll_sheet")
def on_change_payroll_sheet(doc, row=None):
    if doc.get("payroll_sheet"):
        doc.document_amount = payroll_sheet_balance(doc.payroll_sheet)


@on_change(DOCTYPE, "cash_box")
def on_change_cash_box(doc, row=None):
    """The currency of the cash box must be the currency of the account."""
    if not doc.get("cash_box"):
        return
    currency = frappe.db.get_value("Cash Box", doc.cash_box, "currency")
    if doc.get("currency") and currency != doc.currency:
        frappe.throw(MESSAGE_CASH_BOX)


@on_change(DOCTYPE, "interest_amount")
def on_change_interest_amount(doc, row=None):
    _fill_items(doc)


# ---- choices (applied by the form; the same filters are checked at save by the registered choices)


@choice(DOCTYPE, "payroll_sheet", message=MESSAGE_PAYROLL_SHEET)
def payroll_sheet_choice(doc, row=None):
    sheets = frappe.get_all(
        "Payroll Statement",
        filters={"organization": doc.get("organization") or "", "state": ["in", list(PAYROLL_STATES)], "payout_method": "card"},
        fields=["name", "total_amount", "paid_amount"],
    )
    names = [s.name for s in sheets if float(s.total_amount or 0) - float(s.paid_amount or 0) > 0.005]
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "cash_box", message=MESSAGE_CASH_BOX)
def cash_box_choice(doc, row=None):
    filters = {"organization": doc.get("organization") or "", "deletion_mark": 0}
    if doc.get("currency"):
        filters["currency"] = doc.currency
    return filters


@choice(DOCTYPE, "currency_account", message=MESSAGE_CURRENCY_ACCOUNT)
def currency_account_choice(doc, row=None):
    filters = {"owner": doc.get("organization") or "", "deletion_mark": 0}
    if doc.get("currency"):
        filters["currency"] = ["!=", doc.currency]
    return filters


@choice(DOCTYPE, "loan_contract", message="Договір не належить контрагенту або організації")
def loan_contract_choice(doc, row=None):
    return {"counterparty": doc.get("counterparty") or "", "organization": doc.get("organization") or "", "deletion_mark": 0}


@choice(DOCTYPE, "cash_flow_item", message="Стаття призначена для надходжень")
def cash_flow_item_choice(doc, row=None):
    items = frappe.get_all(
        "Cash Flow Item", or_filters=[["direction", "=", "payment"], ["direction", "is", "not set"]], pluck="name"
    )
    return {"name": ["in", items or [""]]}


@choice(DOCTYPE, "income_expense_item", message="Стаття не є статтею витрат")
def income_expense_item_choice(doc, row=None):
    return {"item_kind": "expense"}


@choice(DOCTYPE, "business_line", message="Напрям діяльності позначено на видалення")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


# ---- server checks


def _missing(label):
    frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)


def _clear_irrelevant(doc):
    """The fields of other kinds are cleared at save; the items stay only where they are required."""
    kind = doc.get("operation_kind")
    for fieldname, kinds in KIND_FIELDS.items():
        if kind not in kinds:
            doc.set(fieldname, 0 if fieldname == "interest_amount" else None)
    if kind != "currency_exchange":
        doc.currency_deal_kind = None
    if kind not in TABLES["taxes"]:
        doc.set("taxes", [])
    if not items_required(doc):
        doc.income_expense_item = None
        doc.business_line = None


def _check_payroll_sheet(doc):
    if not doc.get("payroll_sheet"):
        return
    values = frappe.db.get_value("Payroll Statement", doc.payroll_sheet, ["organization", "state", "payout_method"], as_dict=True)
    if not values or values.organization != doc.get("organization") or values.state not in PAYROLL_STATES or values.payout_method != "card":
        frappe.throw(MESSAGE_PAYROLL_SHEET)
    if float(doc.get("document_amount") or 0) > payroll_sheet_balance(doc.payroll_sheet) + 0.005:
        frappe.throw(MESSAGE_PAYROLL_BALANCE)


def _check_cash_box(doc):
    if doc.get("cash_box"):
        values = frappe.db.get_value("Cash Box", doc.cash_box, ["organization", "currency"], as_dict=True)
        if values and values.organization != doc.get("organization"):
            frappe.throw("Каса не належить організації")
        if values and doc.get("currency") and values.currency != doc.currency:
            frappe.throw(MESSAGE_CASH_BOX)


def _check_currency_account(doc):
    if doc.get("currency_account"):
        values = frappe.db.get_value("Bank Account", doc.currency_account, ["owner", "currency"], as_dict=True)
        if values and values.owner != doc.get("organization"):
            frappe.throw("Рахунок не належить організації")
        if values and values.currency == doc.get("currency"):
            frappe.throw(MESSAGE_CURRENCY_ACCOUNT)


def _check_received_amount(doc):
    """T-3025: the amount actually credited to `currency_account` (the commercial rate of the deal) is not negative."""
    if float(doc.get("received_amount") or 0) < 0:
        frappe.throw("Зараховану суму не може бути від'ємною")


def _check_amounts(doc):
    kind = doc.get("operation_kind")
    if kind in TABLE_KINDS:
        # read-only for the kinds with a table: the amount is the sum of the rows, a manual value is ignored
        if kind in TABLES["payment_details"]:
            doc.document_amount = round(sum(float(r.get("payment_amount") or 0) for r in _rows(doc)), 2)
        elif kind == "tax_payment":
            doc.document_amount = round(sum(float(r.get("amount") or 0) for r in _rows(doc, "taxes")), 2)
    amount = round(float(doc.get("document_amount") or 0), 2)
    if amount <= 0:
        frappe.throw("Сума документа має бути більшою за нуль")
    interest = _interest(doc)
    if interest < 0 or interest > amount:
        frappe.throw(MESSAGE_INTEREST)


def check_kind_fields(doc):
    """Server checks of GRO-162: the fields of the kind, the items, the interest and the amount."""
    kind = doc.get("operation_kind")
    _clear_irrelevant(doc)
    check_tax_rows(doc)  # GRO-164
    for fieldname, kinds in KIND_MANDATORY.items():
        if kind in kinds and not doc.get(fieldname):
            # платіж з 1С «Прочее списание» без контрагента (поповнення електронного рахунку ПДВ, погашення кредиту
            # банку) — як у 1С і в перенесених раніше документах
            if fieldname == "counterparty" and kind == "other_settlements" and frappe.flags.get("in_migration_utp"):
                continue
            _missing(LABELS[fieldname])
    if not doc.get("cash_flow_item"):
        _missing(LABELS["cash_flow_item"])
    _check_amounts(doc)
    _check_payroll_sheet(doc)
    _check_cash_box(doc)
    _check_currency_account(doc)
    _check_received_amount(doc)
    if items_required(doc):
        if not doc.get("income_expense_item"):
            _missing(LABELS["income_expense_item"])
        if not doc.get("business_line"):
            _missing(LABELS["business_line"])


# ---- tax rows (GRO-164)

# code of Tax Kind -> budget charge kind; a tax without a code here is chosen by hand
CHARGE_KINDS = {
    "vat": "vat",
    "income_tax": "income_tax",
    "pit": "pit",
    "military_levy": "military_levy",
    "ssc": "ssc_self",
    "single_tax": "single_tax",
}
BUDGET_CHARGE_KINDS = ("single_tax", "pit", "military_levy", "ssc_self", "income_tax", "vat")


def default_tax_period(doc):
    """The first day of the month before the document date."""
    day = frappe.utils.getdate(_date(doc))
    return frappe.utils.get_first_day(frappe.utils.add_months(day, -1))


def _tax_in_force(tax):
    """Tax Kind has no groups, activity flag or validity dates: a tax is in force while it is not marked for deletion."""
    return bool(tax) and frappe.db.get_value("Tax Kind", tax, "deletion_mark") in (0, None, False)


def _active_taxes(doc):
    return frappe.get_all("Tax Kind", filters={"deletion_mark": 0}, pluck="name", order_by="code asc")


def _fill_tax_row(doc, row):
    """The charge kind follows the tax when the mapping is unambiguous; the period defaults to the previous month."""
    mapped = CHARGE_KINDS.get(row.get("tax") or "")
    if mapped:
        row.charge_kind = mapped
    if not row.get("tax_period"):
        row.tax_period = default_tax_period(doc)
    if row.get("amount") is None:
        row.amount = 0


@on_change(DOCTYPE, "taxes.tax")
def on_change_row_tax(doc, row=None):
    """The tax gives the charge kind (the budget account for the order print comes from the tax itself)."""
    if row is None:
        return
    if not row.get("tax"):
        return
    if row.get("tax") not in CHARGE_KINDS:
        row.charge_kind = row.get("charge_kind") if row.get("charge_kind") in BUDGET_CHARGE_KINDS else None
    _fill_tax_row(doc, row)


@on_change(DOCTYPE, "taxes.amount")
def on_change_row_tax_amount(doc, row=None):
    doc.document_amount = round(sum(float(r.get("amount") or 0) for r in _rows(doc, "taxes")), 2)


@_row_choice("taxes.tax", "Податок „{значення}“ не діє на дату документа")
def row_tax_choice(doc, row=None):
    return {"deletion_mark": 0}


@frappe.whitelist()
def fill_by_taxes(doc):
    """Command «Заповнити за податками»: a row for each active tax that is in force on the document date, none twice."""
    if isinstance(doc, str):
        doc = frappe.get_doc(frappe.parse_json(doc))
    present = {row.get("tax") for row in _rows(doc, "taxes")}
    period = default_tax_period(doc)
    for tax in _active_taxes(doc):
        if tax in present:
            continue
        row = doc.append("taxes", {"tax": tax, "tax_period": period, "amount": 0})
        _fill_tax_row(doc, row)
    for position, row in enumerate(_rows(doc, "taxes"), start=1):
        row.idx = position
    return doc


def check_tax_rows(doc):
    """Server checks of GRO-164: tax in force, charge kind, period normalized and not after the date, amount > 0."""
    if doc.get("operation_kind") not in TABLES["taxes"]:
        return
    date = frappe.utils.getdate(_date(doc))
    for number, row in enumerate(_rows(doc, "taxes"), start=1):
        row.idx = number
        if not row.get("tax"):
            frappe.throw(f"У рядку {number} не вказано податок")
        if not _tax_in_force(row.tax):
            frappe.throw(f"Податок „{row.tax}“ не діє на дату документа")
        mapped = CHARGE_KINDS.get(row.tax)
        if mapped:
            row.charge_kind = mapped
        if not row.get("charge_kind"):
            frappe.throw(f"У рядку {number} не вказано вид розрахунку з бюджетом")
        if row.charge_kind not in BUDGET_CHARGE_KINDS:
            frappe.throw(f"У рядку {number} недопустимий вид розрахунку з бюджетом „{row.charge_kind}“")
        if not row.get("tax_period"):
            row.tax_period = default_tax_period(doc)
        row.tax_period = frappe.utils.get_first_day(frappe.utils.getdate(row.tax_period))
        if row.tax_period > date:
            frappe.throw(f"Період у рядку {number} не може бути пізніше дати документа")
        if float(row.get("amount") or 0) <= 0:
            frappe.throw(f"Сума в рядку {number} має бути більшою за нуль")


# GRO-337: kind «Інші розрахунки з контрагентами» (ledger_account, other_contract)
from beeone_app.money import settlement_account  # noqa: E402

settlement_account.register(DOCTYPE)
