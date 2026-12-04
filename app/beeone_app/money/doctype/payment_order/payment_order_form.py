# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Order: behaviour of the header — number, date, kind, organization, payer account, currency (GRO-200);
counterparty, recipient account, loan contract, cash flow item, priority, execution date (GRO-201).

Source: docs/гроші/платіжне-доручення.md (Поведінка полів › Шапка), docs/гроші/списання-з-рахунку.md (the same rules).
The document is not posted, so the closed period is not checked.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.money import amounts
from beeone_app.money import payment_purpose as purpose
from beeone_app.money.doctype.bank_payment.bank_payment_form import (
    _row_choice,
    _user_organization,
    default_cash_flow_item,
    main_bank_account,
    payment_request_balance,
)
from beeone_app.money.doctype.cash_payment import cash_payment_form as cash

DOCTYPE = "Payment Order"
STATE_PREPARED = "prepared"
TABLES = {"payment_details": ("supplier_payment", "customer_refund"), "taxes": ("tax_payment",)}

# fields that belong to some kinds only
KIND_FIELDS = {"loan_contract": ("loan_repayment",), "payroll_sheet": ("payroll",)}

DEFAULT_PRIORITY = "5"
TAX_PRIORITY = "3"

CONFIRM_CLEAR = "Очистити несумісні поля й рядки?"
MESSAGE_ORGANIZATION = "Немає доступу до організації"


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _rows(doc, table="payment_details"):
    return list(doc.get(table) or [])


def _account_values(account):
    if not account:
        return None
    return frappe.db.get_value("Bank Account", account, ["owner", "currency", "is_closed"], as_dict=True)


def check_kind_allowed(doc):
    """The kind «payroll» needs the functional option «use_payroll»."""
    from beeone_app.company.settings import get_setting

    if doc.get("operation_kind") == "payroll" and not get_setting("use_payroll"):
        frappe.throw("Вид «Виплата зарплати» недоступний: не ведеться облік зарплати")


def _apply_account(doc):
    """The currency of the document is the currency of the payer account; a recipient account in another one is cleared."""
    values = _account_values(doc.get("bank_account"))
    if values and values.currency:
        doc.currency = values.currency
    if doc.get("counterparty_bank_account") and doc.get("currency"):
        if frappe.db.get_value("Bank Account", doc.counterparty_bank_account, "currency") != doc.currency:
            doc.counterparty_bank_account = None


@on_create(DOCTYPE)
def on_create_payment_order(doc):
    doc.posting_date = frappe.utils.today()
    doc.operation_kind = "supplier_payment"
    doc.organization = _user_organization()
    doc.bank_account = main_bank_account(doc.organization)
    if doc.bank_account:
        doc.currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency")
    doc.order_state = STATE_PREPARED
    doc.payment_priority = DEFAULT_PRIORITY
    doc.payment_date = doc.posting_date
    doc.cash_flow_item = default_cash_flow_item(doc.operation_kind)


@on_copy(DOCTYPE)
def on_copy_payment_order(doc, source):
    # the kind stays as in the original; the new number is given at save by the numbering
    doc.posting_date = frappe.utils.today()
    doc.order_state = STATE_PREPARED


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    date = _date(doc)
    if doc.get("payment_date") and str(doc.payment_date)[:10] < date:
        doc.payment_date = date


def _incompatible(doc, kind):
    fields = [name for name, kinds in KIND_FIELDS.items() if kind not in kinds and doc.get(name)]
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
            doc.set(name, None)
        for name in tables:
            doc.set(name, [])
    item = default_cash_flow_item(kind)
    if item:
        doc.cash_flow_item = item
    doc.payment_priority = TAX_PRIORITY if kind == "tax_payment" else DEFAULT_PRIORITY


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    doc.counterparty_bank_account = None
    for detail in _rows(doc):
        detail.contract = None
    doc.bank_account = main_bank_account(doc.get("organization"))
    _apply_account(doc)


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account(doc, row=None):
    _apply_account(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    """The currency is read-only: it changes only through the payer account."""
    values = _account_values(doc.get("bank_account"))
    if values and values.currency:
        doc.currency = values.currency


# ---------------------------------------------------------------- GRO-201: counterparty, recipient account, loan, item

COUNTERPARTY_KINDS = ("supplier_payment", "customer_refund", "loan_repayment", "tax_payment", "payroll")
CONTRACT_KINDS = {"supplier_payment": "with_supplier", "customer_refund": "with_customer"}
PRIORITIES = ("1", "2", "3", "4", "5", "6")

MESSAGE_COUNTERPARTY = "Контрагент не підходить для цього документа"
MESSAGE_ACCOUNT = "Рахунок не належить контрагенту"
MESSAGE_LOAN_CONTRACT = "Договір не належить контрагенту / організації"
MESSAGE_ITEM_DIRECTION = "Стаття руху грошових коштів має напрям „Надходження“"
MESSAGE_PRIORITY = "Черговість платежу має бути від 1 до 6"
MESSAGE_PAYMENT_DATE = "Дата виконання не може бути раніше дати документа"


def _open_accounts(counterparty):
    return frappe.get_all(
        "Bank Account",
        filters={"owner_type": "counterparty", "owner": counterparty, "is_closed": 0, "deletion_mark": 0},
        pluck="name",
    )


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
    if not kind:
        return None
    found = _contracts(doc, kind)
    return found[0] if len(found) == 1 else None


def _fill_counterparty_account(doc, contract=None):
    """The account of the contract, else the only open account of the counterparty that is in the currency."""
    account = None
    if contract and frappe.get_meta("Counterparty Contract").has_field("bank_account"):
        account = frappe.db.get_value("Counterparty Contract", contract, "bank_account")
    if not account:
        accounts = _open_accounts(doc.get("counterparty"))
        account = accounts[0] if len(accounts) == 1 else None
    if account:
        doc.counterparty_bank_account = account


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    counterparty = doc.get("counterparty")
    for detail in _rows(doc):
        if detail.get("contract") and frappe.db.get_value("Counterparty Contract", detail.contract, "counterparty") != counterparty:
            detail.contract = None
    if not counterparty:
        return
    contract = _single_contract(doc)
    if contract:
        for detail in _rows(doc):
            if not detail.get("contract"):
                detail.contract = contract
    if doc.get("counterparty_bank_account") and frappe.db.get_value(
        "Bank Account", doc.counterparty_bank_account, "owner"
    ) != counterparty:
        doc.counterparty_bank_account = None
    _fill_counterparty_account(doc, contract)
    if doc.get("operation_kind") == "loan_repayment" and not doc.get("loan_contract"):
        found = _contracts(doc)
        if len(found) == 1:
            doc.loan_contract = found[0]


@on_change(DOCTYPE, "loan_contract")
def on_change_loan_contract(doc, row=None):
    if doc.get("loan_contract") and not doc.get("counterparty_bank_account"):
        _fill_counterparty_account(doc, doc.loan_contract)
    rebuild_purpose(doc)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind_loan(doc, row=None):
    if doc.get("operation_kind") == "loan_repayment" and doc.get("counterparty") and not doc.get("loan_contract"):
        found = _contracts(doc)
        if len(found) == 1:
            doc.loan_contract = found[0]


def check_counterparty_header(doc):
    """Server checks of GRO-201: recipient account, loan contract, cash flow item, priority, execution date."""
    if doc.get("counterparty_bank_account"):
        account = frappe.db.get_value(
            "Bank Account", doc.counterparty_bank_account, ["owner", "owner_type", "is_closed", "currency"], as_dict=True
        )
        if account:
            if account.owner_type != "counterparty" or account.owner != doc.get("counterparty"):
                frappe.throw(MESSAGE_ACCOUNT)
            if doc.is_new() or doc.has_value_changed("counterparty_bank_account"):
                if account.is_closed:
                    frappe.throw("Рахунок контрагента закрито")
                if doc.get("currency") and account.currency != doc.currency:
                    frappe.throw("Валюта рахунку контрагента не збігається з валютою платежу")
    if doc.get("loan_contract"):
        values = frappe.db.get_value("Counterparty Contract", doc.loan_contract, ["counterparty", "organization"], as_dict=True)
        if values and (values.counterparty != doc.get("counterparty") or values.organization != doc.get("organization")):
            frappe.throw(MESSAGE_LOAN_CONTRACT)
    if doc.get("cash_flow_item"):
        if frappe.db.get_value("Cash Flow Item", doc.cash_flow_item, "direction") == "receipt":
            frappe.throw(MESSAGE_ITEM_DIRECTION)
    if str(doc.get("payment_priority") or "") not in PRIORITIES:
        frappe.throw(MESSAGE_PRIORITY)
    if doc.get("payment_date") and str(doc.payment_date)[:10] < _date(doc):
        frappe.throw(MESSAGE_PAYMENT_DATE)


# ---------------------------------------------------------------- server checks
#
# The document class is outside this task, so the checks run as the @totals handler of the platform validate.


def check_header(doc):
    """The payer account is an open account of the organization; the currency is its currency; the date and the kind
    are changed only in the state «Підготовлено»."""
    check_kind_allowed(doc)
    if not doc.get("posting_date"):
        frappe.throw("Не заповнено поле „Дата“")
    values = _account_values(doc.get("bank_account"))
    if values:
        if doc.get("organization") and values.owner != doc.organization:
            frappe.throw("Рахунок не належить організації")
        if values.is_closed and (doc.is_new() or doc.has_value_changed("bank_account")):
            frappe.throw("Рахунок закрито")
        if values.currency:
            doc.currency = values.currency  # read-only: a direct change is ignored
    before = None if doc.is_new() else doc.get_doc_before_save()
    if before is not None and before.get("order_state") != STATE_PREPARED:
        if str(before.get("posting_date") or "")[:10] != str(doc.get("posting_date") or "")[:10]:
            frappe.throw("Дату можна змінювати лише в стані „Підготовлено“")
        if before.get("operation_kind") != doc.get("operation_kind"):
            frappe.throw("Вид операції можна змінювати лише в стані „Підготовлено“")


MANUAL_STATES = ("prepared", "sent", "rejected")
STATE_LABELS = {"prepared": "Підготовлено", "sent": "Передано в банк", "paid": "Оплачено", "rejected": "Відхилено банком"}


def check_order_state(doc):
    """The state is changed by hand only among «Підготовлено» ↔ «Передано в банк» ↔ «Відхилено банком»;
    «Оплачено» is set by the system (the flag `system_state_change`)."""
    state = doc.get("order_state")
    if not state or doc.flags.get("system_state_change"):
        return
    before = None if doc.is_new() else doc.get_doc_before_save()
    old = before.get("order_state") if before is not None else None
    if old == state:
        return
    if state not in MANUAL_STATES or (old is not None and old not in MANUAL_STATES):
        frappe.throw(f"Перехід зі стану „{STATE_LABELS.get(old, old or '')}“ у „{STATE_LABELS.get(state, state)}“ неможливий")


def _in_field_change(doc) -> bool:
    """«При зміні» of the form (beeone_app.core.api.field_changed), not a save: the checks of the record do not refuse."""
    flags = getattr(doc, "flags", None)
    return bool(flags is not None and flags.get("in_field_change"))


@totals(DOCTYPE)
def validate_payment_order_header(doc):
    if _in_field_change(doc):
        return
    check_header(doc)
    check_counterparty_header(doc)
    check_order_state(doc)


# ---------------------------------------------------------------- choices
#
# The filters of the form; while a document is being saved they answer «no restriction» and the messages are thrown by
# the checks above.


def _choice(fieldname, **kwargs):
    def decorator(fn):
        def wrapper(doc, row=None):
            return {} if getattr(doc, "_action", None) else fn(doc, row)

        wrapper.__name__ = fn.__name__
        choice(DOCTYPE, fieldname, **kwargs)(wrapper)
        return fn

    return decorator


@_choice("organization", message=MESSAGE_ORGANIZATION)
def organization_choice(doc, row=None):
    from beeone_app.money.doctype.cash_payment.cash_payment_form import _restricted

    return _restricted("Organization", {})


@_choice("bank_account")
def bank_account_choice(doc, row=None):
    return {"owner": doc.get("organization") or "", "is_closed": 0, "deletion_mark": 0}


@_choice("currency")
def currency_choice(doc, row=None):
    values = _account_values(doc.get("bank_account"))
    return {"name": values.currency} if values and values.currency else {}


@_choice("counterparty", message=MESSAGE_COUNTERPARTY)
def counterparty_choice(doc, row=None):
    from beeone_app.money.doctype.cash_payment.cash_payment_form import _restricted

    return _restricted("Counterparty", {"deletion_mark": 0})


@_choice("counterparty_bank_account", message=MESSAGE_ACCOUNT)
def counterparty_bank_account_choice(doc, row=None):
    filters = {"owner_type": "counterparty", "owner": doc.get("counterparty") or "", "is_closed": 0, "deletion_mark": 0}
    if doc.get("currency"):
        filters["currency"] = doc.currency
    return filters


@_choice("loan_contract", message=MESSAGE_LOAN_CONTRACT)
def loan_contract_choice(doc, row=None):
    return {"counterparty": doc.get("counterparty") or "", "organization": doc.get("organization") or "", "deletion_mark": 0}


@_choice("cash_flow_item", message=MESSAGE_ITEM_DIRECTION)
def cash_flow_item_choice(doc, row=None):
    return {"direction": ["in", ["payment", ""]], "deletion_mark": 0}


# ---------------------------------------------------------------- GRO-202: table «Розшифровка платежу»
#
# Columns: contract, basis document, payment amount, VAT rate, VAT. The balance to pay (А3) and the VAT (А5) are those of
# Cash Payment / Bank Payment. Source: docs/гроші/платіжне-доручення.md#тч-розшифровка-платежу.

BASIS_TYPES = {
    "supplier_payment": ("Supplier Invoice for Payment", "Purchase Receipt", "Supplier Order", "Payment Request"),
    "customer_refund": ("Sales Invoice for Payment",),
}
OPEN_APPROVAL_STATE = "approved"
MESSAGE_BASIS_COUNTERPARTY = "Документ не належить контрагенту"
MESSAGE_BASIS_POSTED = "Документ не проведений"
MESSAGE_BASIS_TYPE = "Документ не підходить для цього виду операції"


def _is_table_kind(doc):
    return doc.get("operation_kind") in TABLES["payment_details"]


def _receipt_debt(doc, name):
    """The debt by a receipt: by its own document in the register; a contract settled «by contract» keeps no document in the
    register, then the debt of the contract bounded by the amount of the receipt (GRO-09-1)."""
    debt = cash.settlement_document_debt(doc, name)
    if debt > 0:
        return debt
    receipt = frappe.db.get_value("Purchase Receipt", name, ["contract", "document_amount"], as_dict=True)
    if not receipt or not receipt.contract:
        return debt
    by_contract = float(
        frappe.db.sql(
            """select coalesce(sum(amount_currency), 0) from `tabSupplier Settlements`
            where contract = %s and settlement_type = 'debt' and coalesce(settlement_document, '') = ''""",
            (receipt.contract,),
        )[0][0]
        or 0
    )
    return round(max(min(by_contract, float(receipt.document_amount or 0)), 0), 2)


def basis_balance(doc, doctype, name):
    """А3: what is left to pay by the basis document: invoice — by the register of invoices, order — by the plan,
    receipt — by the debt of the settlements, request — amount minus paid."""
    if not (doctype and name):
        return 0.0
    if doctype in ("Supplier Invoice for Payment", "Sales Invoice for Payment"):
        return cash.invoice_balance(name)
    if doctype == "Supplier Order":
        return cash.order_balance(name)
    if doctype == "Purchase Receipt":
        return _receipt_debt(doc, name)
    if doctype == "Payment Request":
        return payment_request_balance(name)
    return 0.0


def _open_documents(doctype):
    """Names of the documents of the type with a balance above zero."""
    if doctype in ("Supplier Invoice for Payment", "Sales Invoice for Payment"):
        rows = frappe.db.sql(
            "select invoice from `tabInvoices for Payment Register` group by invoice having sum(amount) > 0.005"
        )
    elif doctype == "Supplier Order":
        rows = frappe.db.sql(
            "select planning_document from `tabPayment Calendar` group by planning_document "
            "having sum(amount_currency) > 0.005"
        )
    elif doctype == "Purchase Receipt":
        rows = frappe.db.sql(
            "select settlement_document from `tabSupplier Settlements` where settlement_document_type = %s "
            "and settlement_type = 'debt' group by settlement_document having sum(amount_currency) > 0.005",
            (doctype,),
        )
    elif doctype == "Payment Request":
        rows = frappe.db.sql("select name from `tabPayment Request` where document_amount - paid_amount > 0.005")
    else:
        rows = []
    return [r[0] for r in rows]


def _default_basis_type(doc):
    types = BASIS_TYPES.get(doc.get("operation_kind"))
    return types[0] if types else None


def _link_value(doctype, name, fieldname):
    if not (doctype and name) or not frappe.db.exists("DocType", doctype):
        return None
    if not frappe.get_meta(doctype).has_field(fieldname):
        return None
    return frappe.db.get_value(doctype, name, fieldname)


def _row_vat_default(doc, row):
    """The VAT rate of the contract, else of the basis document; only for a VAT payer and only for a row without one."""
    if row.get("vat_rate") or not cash.is_vat_payer(doc.get("organization"), _date(doc)):
        return
    for doctype, name in (("Counterparty Contract", row.get("contract")), (row.get("basis_document_type"), row.get("basis_document"))):
        value = _link_value(doctype, name, "vat_rate")
        if value:
            row.vat_rate = value
            return


def _recalculate_row_vat(row):
    """А5: VAT included in the payment amount; «Без ПДВ» and 0% give 0."""
    row.vat_amount = float(amounts.vat_amount(row.get("payment_amount"), cash._row_vat_percent(row)))


def _fill_single_contract(doc, row):
    if not row.get("contract"):
        contract = _single_contract(doc)
        if contract:
            row.contract = contract


@on_change(DOCTYPE, "payment_details.contract")
def on_change_row_contract(doc, row=None):
    """The documents of another contract are cleared; the VAT rate follows the contract."""
    if row is None:
        return
    contract = row.get("contract")
    if contract and row.get("basis_document"):
        owner = _link_value(row.get("basis_document_type"), row.basis_document, "contract")
        if owner not in (None, contract):
            row.basis_document = None
    _row_vat_default(doc, row)
    _recalculate_row_vat(row)


@on_change(DOCTYPE, "payment_details.basis_document")
def on_change_row_basis_document(doc, row=None):
    """The basis gives the contract, the balance to pay as the amount and the VAT rate."""
    if row is None or not row.get("basis_document"):
        return
    if not row.get("basis_document_type"):
        row.basis_document_type = _default_basis_type(doc)
    if not row.get("contract"):
        contract = _link_value(row.basis_document_type, row.basis_document, "contract")
        if contract:
            row.contract = contract
    balance = basis_balance(doc, row.basis_document_type, row.basis_document)
    if balance > 0:
        row.payment_amount = round(balance, 2)
    _row_vat_default(doc, row)
    _recalculate_row_vat(row)
    calculate_payment_details_totals(doc)


@on_change(DOCTYPE, "payment_details.payment_amount")
def on_change_row_payment_amount(doc, row=None):
    if row is not None:
        _recalculate_row_vat(row)
        calculate_payment_details_totals(doc)


@on_change(DOCTYPE, "payment_details.vat_rate")
def on_change_row_vat_rate(doc, row=None):
    if row is not None:
        _recalculate_row_vat(row)


@on_change(DOCTYPE, "payment_details.vat_amount")
def on_change_row_vat_amount(doc, row=None):
    """Read-only: a typed value is put back."""
    if row is not None:
        _recalculate_row_vat(row)


def calculate_payment_details_totals(doc):
    """`idx` is 1..n, VAT of the rows by А5, `document_amount` = Σ `payment_amount` for the kinds with the table."""
    rows = _rows(doc)
    for position, row in enumerate(rows, start=1):
        row.idx = position
        _recalculate_row_vat(row)
    if _is_table_kind(doc):
        doc.document_amount = round(sum(float(row.get("payment_amount") or 0) for row in rows), 2)
    elif doc.get("operation_kind") == "tax_payment":
        calculate_tax_totals(doc)


def check_payment_detail_rows(doc):
    """Server checks of the rows: contract, basis document, amount, VAT."""
    from beeone_app.company.settings import get_setting

    if not _is_table_kind(doc):
        return
    use_contracts = get_setting("use_contracts")
    payer = cash.is_vat_payer(doc.get("organization"), _date(doc))
    kind = CONTRACT_KINDS.get(doc.get("operation_kind"))
    for row in _rows(doc):
        number = row.idx
        if use_contracts:
            _fill_single_contract(doc, row)
            if not row.get("contract"):
                frappe.throw(f"У рядку {number} не вибрано договір")
            values = frappe.db.get_value(
                "Counterparty Contract", row.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
            )
            if values and (
                values.counterparty != doc.get("counterparty")
                or values.organization != doc.get("organization")
                or (kind and values.contract_kind != kind)
            ):
                frappe.throw(f"Договір в рядку {number} не належить контрагенту / організації / виду операції")
        if row.get("basis_document"):
            _check_basis(doc, row)
        if not float(row.get("payment_amount") or 0) > 0:
            frappe.throw(f"Сума платежу в рядку {number} має бути більшою за нуль")
        if payer and not row.get("vat_rate"):
            frappe.throw(f"У рядку {number} не вибрано ставку ПДВ")
        vat = float(row.get("vat_amount") or 0)
        if vat < 0 or vat > float(row.payment_amount) + 0.005:
            frappe.throw(f"ПДВ у рядку {number} має бути від 0 до суми платежу")


def _check_basis(doc, row):
    doctype = row.get("basis_document_type") or _default_basis_type(doc)
    if doctype not in BASIS_TYPES.get(doc.get("operation_kind"), ()):
        frappe.throw(MESSAGE_BASIS_TYPE)
    values = frappe.db.get_value(doctype, row.basis_document, ["docstatus", "counterparty"], as_dict=True) if frappe.get_meta(
        doctype
    ).has_field("counterparty") else frappe.db.get_value(doctype, row.basis_document, ["docstatus"], as_dict=True)
    if not values:
        frappe.throw(MESSAGE_BASIS_COUNTERPARTY)
    if values.get("counterparty") and values.counterparty != doc.get("counterparty"):
        frappe.throw(MESSAGE_BASIS_COUNTERPARTY)
    if values.docstatus != 1:
        frappe.throw(MESSAGE_BASIS_POSTED)


@totals(DOCTYPE)
def calculate_payment_order_rows(doc):
    """A kind with the table gets its rows checked and its totals recalculated; the amounts of the API are not trusted."""
    calculate_payment_details_totals(doc)
    if not _in_field_change(doc):
        check_payment_detail_rows(doc)


@_row_choice("payment_details.contract", "Договір „{значення}“ не належить контрагенту / організації / виду операції")
def row_contract_choice(doc, row=None):
    filters = {"counterparty": doc.get("counterparty") or "", "organization": doc.get("organization") or "", "deletion_mark": 0}
    kind = CONTRACT_KINDS.get(doc.get("operation_kind"))
    if kind:
        filters["contract_kind"] = kind
    return filters


@_row_choice("payment_details.basis_document", MESSAGE_BASIS_COUNTERPARTY)
def row_basis_document_choice(doc, row=None):
    """Posted documents of the counterparty and the contract of the row with a balance above zero."""
    doctype = (row.get("basis_document_type") if row else None) or _default_basis_type(doc)
    if not doctype:
        return {}
    filters = {"docstatus": 1}
    meta = frappe.get_meta(doctype)
    if doc.get("counterparty") and meta.has_field("counterparty"):
        filters["counterparty"] = doc.counterparty
    if row and row.get("contract") and meta.has_field("contract"):
        filters["contract"] = row.contract
    filters["name"] = ["in", _open_documents(doctype) or [""]]
    return filters


@_row_choice("payment_details.vat_rate", "Ставку ПДВ вимкнено")
def row_vat_rate_choice(doc, row=None):
    return {"disabled": 0}


# ---------------------------------------------------------------- GRO-203: payroll sheet, taxes, document amount
#
# «Виплата зарплати» is tied to a sheet (not posted: identified by number and date); «Сплата податків» sums the table
# «Податки»; «Інше» and «Погашення кредиту» take the amount by hand. Source: docs/гроші/платіжне-доручення.md
# (Підсумки документа; Відомість; Сума документа).

PAYROLL_STATES = ("approved", "partially_paid")
MESSAGE_PAYROLL_SHEET = "Відомість не підходить: потрібна затверджена відомість організації з залишком до виплати"
MESSAGE_PAYROLL_BALANCE = "Сума перевищує залишок до виплати за відомістю"
MESSAGE_AMOUNT = "Сума документа має бути більшою за нуль"
READONLY_AMOUNT_KINDS = ("supplier_payment", "customer_refund", "tax_payment")


def _sheet_balance(sheet):
    total, paid = frappe.db.get_value("Payroll Statement", sheet, ["total_amount", "paid_amount"]) or (0, 0)
    return round(float(total or 0) - float(paid or 0), 2)


def calculate_tax_totals(doc):
    """`document_amount` = Σ `amount` of the table «Податки»; the priority of taxes is 3."""
    rows = _rows(doc, "taxes")
    for position, row in enumerate(rows, start=1):
        row.idx = position
    doc.document_amount = round(sum(float(row.get("amount") or 0) for row in rows), 2)


def _sheet_purpose(doc):
    """Purpose of a payroll order by А1 (GRO-204); kept when it was edited by hand."""
    rebuild_purpose(doc)


@on_change(DOCTYPE, "payroll_sheet")
def on_change_payroll_sheet(doc, row=None):
    if doc.get("payroll_sheet"):
        doc.document_amount = _sheet_balance(doc.payroll_sheet)
        _sheet_purpose(doc)


@on_change(DOCTYPE, "taxes.amount")
def on_change_tax_amount(doc, row=None):
    calculate_tax_totals(doc)


@on_change(DOCTYPE, "taxes")
def on_change_taxes(doc, row=None):
    if doc.get("operation_kind") == "tax_payment":
        calculate_tax_totals(doc)


@on_change(DOCTYPE, "document_amount")
def on_change_document_amount(doc, row=None):
    """Read-only for the kinds with a table: a typed value is put back to the sum of the rows."""
    kind = doc.get("operation_kind")
    if kind in TABLES["payment_details"]:
        calculate_payment_details_totals(doc)
    elif kind == "tax_payment":
        calculate_tax_totals(doc)


@_choice("payroll_sheet", message=MESSAGE_PAYROLL_SHEET)
def payroll_sheet_choice(doc, row=None):
    sheets = frappe.get_all(
        "Payroll Statement",
        filters={"organization": doc.get("organization") or "", "state": ["in", list(PAYROLL_STATES)]},
        fields=["name", "total_amount", "paid_amount"],
    )
    names = [s.name for s in sheets if float(s.total_amount or 0) - float(s.paid_amount or 0) > 0.005]
    return {"name": ["in", names or [""]]}


def check_amount_and_sheet(doc):
    """Server checks of GRO-203: the sheet for «payroll», the taxes sum, the amount above zero."""
    kind = doc.get("operation_kind")
    if kind == "payroll":
        if not doc.get("payroll_sheet"):
            frappe.throw("Не заповнено поле „Відомість“", frappe.MandatoryError)
        values = frappe.db.get_value("Payroll Statement", doc.payroll_sheet, ["organization", "state"], as_dict=True)
        if not values or values.organization != doc.get("organization") or values.state not in PAYROLL_STATES:
            frappe.throw(MESSAGE_PAYROLL_SHEET)
        if float(doc.get("document_amount") or 0) > _sheet_balance(doc.payroll_sheet) + 0.005:
            frappe.throw(MESSAGE_PAYROLL_BALANCE)
    elif kind == "tax_payment":
        calculate_tax_totals(doc)
    if not round(float(doc.get("document_amount") or 0), 2) > 0:
        frappe.throw(MESSAGE_AMOUNT)


@totals(DOCTYPE)
def validate_payment_order_amount(doc):
    if not _in_field_change(doc):
        check_amount_and_sheet(doc)


# ---------------------------------------------------------------- GRO-204: purpose of the payment (А1), length limit
#
# `purpose_manual` is the service flag «the text was edited by hand»: while it is 0 the purpose is rebuilt by А1 when
# the amounts, the loan contract, the sheet, the documents or the taxes change. A copy keeps both as in the original.

MESSAGE_PURPOSE_REQUIRED = "Не заповнено поле „Призначення платежу“"
MESSAGE_PURPOSE_LENGTH = "Призначення платежу задовге для банку"


def rebuild_purpose(doc):
    """Sets the purpose by А1 unless it was edited by hand; an empty result leaves the text as it is."""
    if doc.get("purpose_manual"):
        return
    text = purpose.build_purpose(doc)
    if text:
        doc.payment_purpose = text


@on_create(DOCTYPE)
def on_create_payment_order_purpose(doc):
    doc.purpose_manual = 0
    rebuild_purpose(doc)


@on_change(DOCTYPE, "payment_purpose")
def on_change_payment_purpose(doc, row=None):
    doc.purpose_manual = 1


@on_change(DOCTYPE, "document_amount")
def on_change_document_amount_purpose(doc, row=None):
    rebuild_purpose(doc)


@on_change(DOCTYPE, "payment_details.payment_amount")
def on_change_row_amount_purpose(doc, row=None):
    rebuild_purpose(doc)


@on_change(DOCTYPE, "payment_details.vat_amount")
def on_change_row_vat_purpose(doc, row=None):
    rebuild_purpose(doc)


@on_change(DOCTYPE, "payment_details.basis_document")
def on_change_row_basis_purpose(doc, row=None):
    rebuild_purpose(doc)


@on_change(DOCTYPE, "payment_details.contract")
def on_change_row_contract_purpose(doc, row=None):
    rebuild_purpose(doc)


@on_change(DOCTYPE, "taxes")
def on_change_taxes_purpose(doc, row=None):
    rebuild_purpose(doc)


def check_purpose(doc):
    """Server checks of GRO-204: filled; not longer than the limit of the exchange format and than 420."""
    text = doc.get("payment_purpose")
    if not (text or "").strip():
        frappe.throw(MESSAGE_PURPOSE_REQUIRED, frappe.MandatoryError)
    if len(text) > min(purpose.purpose_max_length(doc), purpose.ABSOLUTE_MAX_LENGTH):
        frappe.throw(MESSAGE_PURPOSE_LENGTH)


@totals(DOCTYPE)
def validate_payment_order_purpose(doc):
    if not _in_field_change(doc):
        check_purpose(doc)
