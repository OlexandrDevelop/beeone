# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Request: behaviour of the header — creation, copy, date, organization, requester, payment form,
cash box / bank account, currency, rate (GRO-230); counterparty, contract, basis document, cash flow item,
amount, payment date, purpose, comment (GRO-231); choices of the header fields with server checks (GRO-232).

Source: docs/гроші/заявка-на-витрачання-коштів.md (Поведінка полів › Шапка), docs/гроші/надходження-в-касу.md#алгоритми (А1).
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import confirm, on_change, on_copy, on_create, totals
from hivefirm.money.doctype.cash_payment.cash_payment_form import get_rate, main_bank_account, main_cash_box

DOCTYPE = "Payment Request"

CONFIRM_CURRENCY = "Змінити валюту заявки на валюту договору?"
PURPOSE_CONTRACT_TEMPLATE = "Оплата за договором {contract}"
PURPOSE_DOC_TEMPLATE = "Оплата за {document} № {number} від {date}"

DOC_LABELS = {
    "Supplier Invoice for Payment": "Рахунок постачальника",
    "Supplier Order": "Замовлення постачальнику",
    "Purchase Receipt": "Прибуткова накладна",
}


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _apply_rate(doc):
    found = get_rate(doc.get("currency"), _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


def _user_organization():
    from hivefirm.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _user_employee():
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "deletion_mark": 0}, "name")


def _source_currency(doc):
    """The currency of the chosen cash box or bank account; None when there is no source."""
    if doc.get("cash_kind") == "cash" and doc.get("cash_box"):
        return frappe.db.get_value("Cash Box", doc.cash_box, "currency")
    if doc.get("cash_kind") == "bank" and doc.get("bank_account"):
        return frappe.db.get_value("Bank Account", doc.bank_account, "currency")
    return None


def _fill_source(doc):
    """The main cash box (cash) or the main bank account (bank) of the organization, and its currency."""
    if doc.get("cash_kind") == "cash":
        doc.cash_box = main_cash_box(doc.get("organization"))
    else:
        doc.bank_account = main_bank_account(doc.get("organization"))
    _apply_source_currency(doc)


def _apply_source_currency(doc):
    currency = _source_currency(doc)
    if currency:
        doc.currency = currency
    _apply_rate(doc)


def _default_cash_flow_item():
    from hivefirm.company.settings import get_setting
    from hivefirm.money.data.cash_flow_items import get_predefined

    constant = "cash_flow_item_supplier_payments"
    if frappe.get_meta("HiveFirm Settings").has_field(constant):
        value = get_setting(constant)
        if value:
            return value
    try:
        return get_predefined("supplier_payments")
    except KeyError:
        pass
    from hivefirm.money.install import create_cash_flow_items

    create_cash_flow_items()
    try:
        return get_predefined("supplier_payments")
    except KeyError:
        return None


def _single_supplier_contract(counterparty, organization):
    if not counterparty:
        return None
    filters = {
        "counterparty": counterparty,
        "contract_kind": "with_supplier",
        "deletion_mark": 0,
    }
    if organization:
        filters["organization"] = organization
    contracts = frappe.get_all("Counterparty Contract", filters=filters, pluck="name")
    if len(contracts) == 1:
        return contracts[0]
    return None


def _invoice_balance(invoice_name):
    """The balance to pay for Supplier Invoice for Payment (amount minus paid)."""
    if frappe.db.table_exists("tabInvoices for Payment Register"):
        reg_sum = frappe.db.sql(
            "select sum(amount) from `tabInvoices for Payment Register` where invoice = %s",
            (invoice_name,),
        )[0][0]
        if reg_sum is not None:
            return float(reg_sum)

    if frappe.db.table_exists("tabPayment Calendar"):
        cal_sum = frappe.db.sql(
            "select sum(amount_currency) from `tabPayment Calendar` where planning_document = %s",
            (invoice_name,),
        )[0][0]
        if cal_sum is not None and float(cal_sum) != 0:
            return float(cal_sum)

    doc_amount = float(frappe.db.get_value("Supplier Invoice for Payment", invoice_name, "document_amount") or 0)
    paid = 0.0
    for tbl in ("tabCash Payment Detail", "tabBank Payment Detail"):
        if frappe.db.table_exists(tbl):
            val = frappe.db.sql(
                f"select sum(payment_amount) from `{tbl}` where invoice = %s and docstatus != 2",
                (invoice_name,),
            )[0][0]
            if val:
                paid += float(val)
    return max(doc_amount - paid, 0.0)


def _order_balance(order_name):
    """The balance by payment plan of Supplier Order."""
    if frappe.db.table_exists("tabPayment Calendar"):
        cal_sum = frappe.db.sql(
            "select sum(amount_currency) from `tabPayment Calendar` where planning_document = %s",
            (order_name,),
        )[0][0]
        if cal_sum is not None and float(cal_sum) != 0:
            return float(cal_sum)

    order_doc = frappe.get_doc("Supplier Order", order_name)
    calendar_rows = order_doc.get("payment_calendar") or []
    if calendar_rows:
        return float(sum(float(r.get("payment_amount") or 0) for r in calendar_rows))

    return float(order_doc.get("document_amount") or 0)


def _receipt_debt(receipt_name):
    """The debt by Purchase Receipt."""
    if frappe.db.table_exists("tabSupplier Settlements"):
        debt = frappe.db.sql(
            """select sum(amount_currency) from `tabSupplier Settlements`
            where settlement_document = %s and settlement_type = 'debt'""",
            (receipt_name,),
        )[0][0]
        if debt is not None:
            return float(debt)

    receipt_doc = frappe.get_doc("Purchase Receipt", receipt_name)
    return float(receipt_doc.get("debt_amount") or receipt_doc.get("document_amount") or 0)


def _calculate_basis_balance(basis_type, basis_name):
    if basis_type == "Supplier Invoice for Payment":
        return _invoice_balance(basis_name)
    if basis_type == "Supplier Order":
        return _order_balance(basis_name)
    if basis_type == "Purchase Receipt":
        return _receipt_debt(basis_name)
    return 0.0


def _calculate_basis_payment_date(basis_doc, doc):
    doc_date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    due_date = basis_doc.get("due_date")
    if not due_date:
        calendar_rows = basis_doc.get("payment_calendar") or []
        for r in calendar_rows:
            if r.get("payment_date"):
                due_date = r.get("payment_date")
                break
    if not due_date:
        due_date = basis_doc.get("receipt_date")
    if not due_date:
        contract = basis_doc.get("contract") or doc.get("contract")
        term_days = contract and frappe.db.get_value("Counterparty Contract", contract, "payment_term_days")
        base_date = basis_doc.get("posting_date") or doc_date
        if term_days:
            due_date = frappe.utils.add_days(base_date, int(term_days))
        else:
            due_date = base_date

    due_str = str(due_date)[:10]
    return due_str if due_str >= doc_date else doc_date


def _calculate_basis_purpose(basis_type, basis_doc):
    label = DOC_LABELS.get(basis_type) or frappe._(basis_type)
    number = basis_doc.get("supplier_number") or basis_doc.get("name")
    raw_date = basis_doc.get("supplier_date") or basis_doc.get("posting_date")
    formatted_date = frappe.utils.getdate(raw_date).strftime("%d.%m.%Y") if raw_date else ""
    return PURPOSE_DOC_TEMPLATE.format(document=label, number=number, date=formatted_date)


@on_create(DOCTYPE)
def on_create_payment_request(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.requester = _user_employee()
    doc.cash_kind = "bank"
    doc.approval_state = "draft"
    doc.paid_amount = 0
    doc.payment_date = doc.posting_date
    doc.cash_flow_item = _default_cash_flow_item()
    doc.document_amount = 0
    doc.payment_purpose = None
    _fill_source(doc)


@on_copy(DOCTYPE)
def on_copy_payment_request(doc, source):
    doc.approval_state = "draft"
    doc.approved_by = None
    doc.approved_at = None
    doc.rejection_reason = None
    doc.paid_amount = 0
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    if source and source.get("comment"):
        doc.comment = source.comment
    _apply_rate(doc)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _apply_rate(doc)
    if doc.get("posting_date") and (not doc.get("payment_date") or str(doc.payment_date)[:10] < _date(doc)):
        doc.payment_date = doc.posting_date


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    doc.contract = None
    doc.basis_document_type = None
    doc.basis_document = None
    doc.cash_box = None
    doc.bank_account = None


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    doc.contract = _single_supplier_contract(doc.get("counterparty"), doc.get("organization"))
    doc.basis_document_type = None
    doc.basis_document = None


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    contract = doc.get("contract")
    if not contract:
        if doc.get("basis_document"):
            doc.basis_document_type = None
            doc.basis_document = None
        return

    contract_vals = frappe.db.get_value(
        "Counterparty Contract",
        contract,
        ["settlement_currency", "payment_term_days", "contract_name", "name"],
        as_dict=True,
    )
    if not contract_vals:
        return

    settlement_currency = contract_vals.get("settlement_currency")
    if settlement_currency:
        if doc.get("currency") and doc.currency != settlement_currency:
            confirm(CONFIRM_CURRENCY, key="change_currency")
        doc.currency = settlement_currency
        _apply_rate(doc)

    if doc.get("basis_document"):
        basis_type = doc.get("basis_document_type")
        if not basis_type:
            for dt in ("Supplier Invoice for Payment", "Supplier Order", "Purchase Receipt"):
                if frappe.db.exists(dt, doc.basis_document):
                    basis_type = doc.basis_document_type = dt
                    break
        if basis_type and frappe.get_meta(basis_type).has_field("contract"):
            basis_contract = frappe.db.get_value(basis_type, doc.basis_document, "contract")
            if basis_contract != contract:
                doc.basis_document_type = None
                doc.basis_document = None
        else:
            doc.basis_document_type = None
            doc.basis_document = None

    doc_date = doc.get("posting_date") or frappe.utils.today()
    term_days = contract_vals.get("payment_term_days")
    if term_days:
        doc.payment_date = str(frappe.utils.add_days(doc_date, int(term_days)))[:10]
    else:
        doc.payment_date = str(doc_date)[:10]

    if not doc.get("payment_purpose"):
        contract_title = contract_vals.get("contract_name") or contract_vals.get("name") or contract
        doc.payment_purpose = PURPOSE_CONTRACT_TEMPLATE.format(contract=contract_title)


@on_change(DOCTYPE, "basis_document")
def on_change_basis_document(doc, row=None):
    basis_name = doc.get("basis_document")
    if not basis_name:
        return

    basis_type = doc.get("basis_document_type")
    if not basis_type:
        for dt in ("Supplier Invoice for Payment", "Supplier Order", "Purchase Receipt"):
            if frappe.db.exists(dt, basis_name):
                basis_type = doc.basis_document_type = dt
                break

    if not basis_type or not frappe.db.exists(basis_type, basis_name):
        return

    basis_doc = frappe.get_doc(basis_type, basis_name)

    if basis_doc.get("contract"):
        doc.contract = basis_doc.contract

    if basis_doc.get("currency"):
        doc.currency = basis_doc.currency
        _apply_rate(doc)

    doc.document_amount = _calculate_basis_balance(basis_type, basis_name)
    doc.payment_date = _calculate_basis_payment_date(basis_doc, doc)
    doc.payment_purpose = _calculate_basis_purpose(basis_type, basis_doc)


@on_change(DOCTYPE, "basis_document_type")
def on_change_basis_document_type(doc, row=None):
    if doc.get("basis_document") and doc.get("basis_document_type"):
        if not frappe.db.exists(doc.basis_document_type, doc.basis_document):
            doc.basis_document = None


@on_change(DOCTYPE, "cash_kind")
def on_change_cash_kind(doc, row=None):
    doc.cash_box = None
    doc.bank_account = None
    _fill_source(doc)


@on_change(DOCTYPE, "cash_box")
def on_change_cash_box(doc, row=None):
    _apply_source_currency(doc)


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account(doc, row=None):
    _apply_source_currency(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    _apply_rate(doc)


# exchange_rate / exchange_multiplicity: a manual change starts no other handler (no handlers registered)
# cash_flow_item: при зміні нічого не перераховується (no handlers registered)
# document_amount: при зміні нічого не перераховується (no handlers registered)
# payment_purpose / comment: без впливу на інші поля (no handlers registered)


# ---------------------------------------------------------------- GRO-232: choices of the header and server checks
#
# The filters drive the form; the registered choices are checked at save before the header checks below, so the ones
# whose message differs from the generic filter message (cash box / bank account / currency) answer «no restriction»
# while a document is being saved and the checks throw the exact messages.

BASIS_TYPES = tuple(DOC_LABELS)
CASH_KINDS = ("cash", "bank")
MESSAGE_ORGANIZATION = "Немає доступу до організації"
MESSAGE_CONTRACT = "Договір не належить контрагенту / організації"
MESSAGE_BASIS = "Документ не належить контрагенту"
MESSAGE_CASH_BOX = "Каса не належить організації"
MESSAGE_BANK_ACCOUNT = "Рахунок не належить організації"
MESSAGE_ACCOUNT_CLOSED = "Рахунок закрито"
MESSAGE_CURRENCY = "Валюта має збігатися з валютою каси/рахунку"
MESSAGE_ITEM_DIRECTION = "Стаття руху має відповідати напряму виплати"


def _saving(doc):
    return bool(getattr(doc, "_action", None))


def _basis_filters(doc):
    filters = {"docstatus": 1}
    if doc.get("counterparty"):
        filters["counterparty"] = doc.counterparty
    if doc.get("contract"):
        filters["contract"] = doc.contract
    return filters


def _basis_names(doc):
    """The names of the posted documents of the type for the counterparty and contract with a balance to pay > 0."""
    basis_type = doc.get("basis_document_type")
    if basis_type not in BASIS_TYPES:
        return []
    names = frappe.get_all(basis_type, filters=_basis_filters(doc), pluck="name")
    return [n for n in names if _calculate_basis_balance(basis_type, n) > 0]


@choice(DOCTYPE, "organization", message=MESSAGE_ORGANIZATION)
def organization_choice(doc, row=None):
    from hivefirm.money.doctype.cash_payment.cash_payment_form import _restricted

    return _restricted("Organization", {})


@choice(DOCTYPE, "requester", message="Співробітник не працює в організації")
def requester_choice(doc, row=None):
    return {"organization": doc.get("organization") or ""}


@choice(DOCTYPE, "counterparty", message="Контрагент недоступний для вибору")
def counterparty_choice(doc, row=None):
    from hivefirm.counterparties.access import allowed_access_groups

    filters = {"is_group": 0, "deletion_mark": 0}
    groups = allowed_access_groups()
    if groups is not None:
        filters["access_group"] = ["in", list(groups) + [""]]
    return filters


@choice(DOCTYPE, "contract", message=MESSAGE_CONTRACT)
def contract_choice(doc, row=None):
    return {
        "counterparty": doc.get("counterparty") or "",
        "organization": doc.get("organization") or "",
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "basis_document", message=MESSAGE_BASIS)
def basis_document_choice(doc, row=None):
    return {"name": ["in", _basis_names(doc) or [""]]}


@choice(DOCTYPE, "cash_box", message=MESSAGE_CASH_BOX)
def cash_box_choice(doc, row=None):
    return {"organization": doc.get("organization") or "", "deletion_mark": 0}


@choice(DOCTYPE, "bank_account")
def bank_account_choice(doc, row=None):
    if _saving(doc):
        return {}
    return {"owner": doc.get("organization") or "", "is_closed": 0, "deletion_mark": 0}


@choice(DOCTYPE, "currency")
def currency_choice(doc, row=None):
    if _saving(doc):
        return {}
    currency = _source_currency(doc)
    if currency:
        return {"name": currency}
    return {}


@choice(DOCTYPE, "cash_flow_item", message=MESSAGE_ITEM_DIRECTION)
def cash_flow_item_choice(doc, row=None):
    items = frappe.get_all(
        "Cash Flow Item", or_filters=[["direction", "=", "payment"], ["direction", "is", "not set"]], pluck="name"
    )
    return {"name": ["in", items or [""]], "deletion_mark": 0}


def check_choices(doc):
    """The server side of the choices that the registered Link choices do not cover or must word differently."""
    if doc.get("cash_kind") not in CASH_KINDS:
        frappe.throw("Форма оплати має бути «Готівка» або «Безготівкові»")

    basis_type = doc.get("basis_document_type")
    basis = doc.get("basis_document")
    if basis:
        if basis_type not in BASIS_TYPES:
            frappe.throw(MESSAGE_BASIS)
        if not frappe.db.exists(basis_type, basis):
            frappe.throw(MESSAGE_BASIS)
        values = frappe.db.get_value(basis_type, basis, ["counterparty", "contract", "docstatus"], as_dict=True)
        if values.counterparty != doc.get("counterparty"):
            frappe.throw(MESSAGE_BASIS)
        if values.docstatus != 1:
            frappe.throw("Документ-підстава не проведений")
        if doc.get("contract") and values.contract and values.contract != doc.contract:
            frappe.throw(MESSAGE_BASIS)

    if doc.get("cash_box") and doc.cash_kind == "cash":
        if frappe.db.get_value("Cash Box", doc.cash_box, "organization") != doc.get("organization"):
            frappe.throw(MESSAGE_CASH_BOX)

    if doc.get("bank_account") and doc.cash_kind == "bank":
        values = frappe.db.get_value("Bank Account", doc.bank_account, ["owner", "is_closed"], as_dict=True)
        if values:
            if values.owner != doc.get("organization"):
                frappe.throw(MESSAGE_BANK_ACCOUNT)
            if values.is_closed and (doc.is_new() or doc.has_value_changed("bank_account")):
                frappe.throw(MESSAGE_ACCOUNT_CLOSED)

    source_currency = _source_currency(doc)
    if source_currency:
        if doc.get("currency") != source_currency:
            frappe.throw(MESSAGE_CURRENCY)
    elif doc.get("currency") and not _multi_currency_allowed(doc):
        frappe.throw(MESSAGE_CURRENCY)


def _multi_currency_allowed(doc):
    """Without a cash box / bank account any currency is allowed with use_multi_currency; otherwise the contract's."""
    from hivefirm.company.settings import get_setting

    if get_setting("use_multi_currency"):
        return True
    contract = doc.get("contract")
    contract_currency = contract and frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
    return not contract_currency or contract_currency == doc.get("currency")


@totals(DOCTYPE)
def validate_payment_request_choices(doc):
    check_choices(doc)


@totals(DOCTYPE)
def calculate_balance(doc):
    """The totals row «Залишок» = document_amount − paid_amount: shown in the form, not stored (GRO-236)."""
    doc.balance = frappe.utils.flt(doc.get("document_amount")) - frappe.utils.flt(doc.get("paid_amount"))
