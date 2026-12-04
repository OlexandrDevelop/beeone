# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Request on the basis of the purchase documents (GRO-237): the shared part.

Source of truth: docs/гроші/заявка-на-витрачання-коштів.md (section «Введення на підставі», the fields filled on the
basis). The three entry points (Supplier Invoice for Payment, Supplier Order, Purchase Receipt) are in
doctype/payment_request/payment_request_basis.py; here are the registration in the platform `BASIS` and the parts the
three of them share: the checks of the basis, the defaults of the new request and the warning about the earlier requests.
"""

import frappe

TARGET = "Payment Request"
SOURCES = (
    ("Supplier Invoice for Payment", "make_payment_request_from_invoice"),
    ("Supplier Order", "make_payment_request_from_order"),
    ("Purchase Receipt", "make_payment_request_from_receipt"),
)
BASIS_MODULE = "beeone_app.money.doctype.payment_request.payment_request_basis"
LABEL = "Заявка на витрачання коштів"

MESSAGE_NOT_POSTED = "Документ-підстава не проведений"
MESSAGE_NOTHING_TO_PAY = "Немає залишку до оплати"
MESSAGE_EXISTING = "Для документа вже є заявки на суму {amount}"

# the requests that no longer claim money: rejected, cancelled, marked for deletion
CLOSED_STATES = ("rejected",)


def basis_entries() -> list[dict]:
    """Rows of the platform `BASIS`: a posted purchase document → a draft Payment Request."""
    return [
        {
            "source": source,
            "target": TARGET,
            "label": LABEL,
            "method": f"{BASIS_MODULE}.{method}",
            "args": {"source_name": "{name}"},
            "submitted": 1,
        }
        for source, method in SOURCES
    ]


def load_basis(doctype, name):
    """The posted basis document; an unposted one is rejected."""
    basis = frappe.get_doc(doctype, name)
    if basis.docstatus != 1:
        frappe.throw(MESSAGE_NOT_POSTED)
    return basis


def format_amount(value) -> str:
    """600.0 → «600,00»; the thousands are separated by a space."""
    return f"{frappe.utils.flt(value):,.2f}".replace(",", " ").replace(".", ",")


def open_requests_amount(basis_type, basis_name) -> float:
    """The sum of the requests already created for the document (not rejected, not cancelled, not deleted)."""
    rows = frappe.get_all(
        TARGET,
        filters={
            "basis_document_type": basis_type,
            "basis_document": basis_name,
            "docstatus": ["!=", 2],
            "deletion_mark": 0,
            "approval_state": ["not in", CLOSED_STATES],
        },
        pluck="document_amount",
    )
    return sum(frappe.utils.flt(value) for value in rows)


def warn_existing_requests(basis_type, basis_name):
    """A second request for the same document is allowed; the warning does not block."""
    existing = open_requests_amount(basis_type, basis_name)
    if existing > 0:
        frappe.msgprint(MESSAGE_EXISTING.format(amount=format_amount(existing)), alert=True)


def build_request(basis_type, basis, amount, payment_date):
    """A draft Payment Request filled from the basis; the remainder and the date are calculated by the caller.

    Currency is the currency of the basis; the form of payment is the default of the document («Безготівкові», the
    contract does not keep the main form of payment) with the main bank account of the organization.
    """
    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate, main_bank_account
    from beeone_app.money.doctype.payment_request.payment_request_form import (
        _calculate_basis_purpose,
        _default_cash_flow_item,
        _user_employee,
    )

    amount = frappe.utils.flt(amount, 2)
    if amount <= 0:
        frappe.throw(MESSAGE_NOTHING_TO_PAY)

    today = frappe.utils.nowdate()
    doc = frappe.new_doc(TARGET)
    doc.organization = basis.organization
    doc.counterparty = basis.counterparty
    doc.contract = basis.contract
    doc.basis_document_type = basis_type
    doc.basis_document = basis.name
    doc.requester = _user_employee()
    doc.approval_state = "draft"
    doc.paid_amount = 0
    doc.posting_date = today
    doc.posting_time = frappe.utils.nowtime()
    doc.cash_kind = "bank"
    doc.bank_account = main_bank_account(basis.organization)
    doc.currency = basis.currency
    found = get_rate(doc.currency, today)
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found
    doc.cash_flow_item = _default_cash_flow_item()
    doc.document_amount = amount
    doc.payment_date = str(payment_date)[:10]
    doc.payment_purpose = _calculate_basis_purpose(basis_type, basis)
    warn_existing_requests(basis_type, basis.name)
    return doc


# ---------------------------------------------------------------- GRO-133: Cash Payment on the basis of other documents
# Source: docs/гроші/видаток-з-каси.md («Введення на підставі», «Цей створюється на підставі»).
# The Payroll Statement → Cash Payment entry («Видаток з каси», kind «Виплата зарплати») is registered by
# beeone_app.payroll (make_payout), so it is not registered again here: a second entry would give two buttons.

CASH_TARGET = "Cash Payment"
CASH_LABEL = "Видаток з каси"
CASH_MODULE = "beeone_app.money.basis"
CASH_SOURCES = (
    ("Supplier Invoice for Payment", "make_cash_payment_from_invoice", {"submitted": 1}),
    ("Supplier Order", "make_cash_payment_from_order", {"submitted": 1}),
    ("Purchase Receipt", "make_cash_payment_from_receipt", {"submitted": 1}),
    ("Payment Request", "make_cash_payment_from_request", {"when": {"approval_state": "approved"}}),
    ("Customer Return", "make_cash_payment_from_customer_return", {"submitted": 1}),
    ("Cash Receipt", "make_cash_payment_from_cash_receipt", {"submitted": 1, "when": {"operation_kind": "customer_payment"}}),
)


def cash_payment_basis_entries() -> list[dict]:
    """Rows of the platform `BASIS`: six documents → a draft Cash Payment."""
    entries = []
    for source, method, extra in CASH_SOURCES:
        entries.append(
            {
                "source": source,
                "target": CASH_TARGET,
                "label": CASH_LABEL,
                "method": f"{CASH_MODULE}.{method}",
                "args": {"source_name": "{name}"},
                **extra,
            }
        )
    return entries


def _basis_text(basis_type, basis) -> str:
    from beeone_app.money.doctype.payment_request.payment_request_form import _calculate_basis_purpose

    return _calculate_basis_purpose(basis_type, basis)


def _counterparty_name(counterparty) -> str:
    return (frappe.db.get_value("Counterparty", counterparty, "counterparty_name") or counterparty) if counterparty else ""


def _new_cash_payment(kind, organization, currency):
    """A draft Cash Payment with the defaults of the creation: the main box of the organization, its currency and cashier,
    the rate (А1) and the cash flow item (А4); the identity document, attachment and comment stay empty."""
    from beeone_app.money.doctype.cash_payment import cash_payment_form as cash

    doc = frappe.new_doc(CASH_TARGET)
    doc.operation_kind = kind
    doc.organization = organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.cash_box = cash.main_cash_box(organization)
    values = frappe.db.get_value("Cash Box", doc.cash_box, ["currency", "cashier"], as_dict=True) if doc.cash_box else None
    doc.currency = (values.currency if values else None) or currency
    doc.cashier = values.cashier if values else None
    cash._apply_rate(doc)
    doc.cash_flow_item = cash.default_cash_flow_item(kind)
    doc.document_amount = 0
    return doc


def _finish_cash_payment(doc, amount, issued_to, basis_text=None):
    """A zero remainder is refused; else the row, the total and the texts of the document are filled."""
    from beeone_app.money.doctype.cash_payment import cash_payment_form as cash

    amount = round(frappe.utils.flt(amount), 2)
    if amount <= 0:
        frappe.throw(MESSAGE_NOTHING_TO_PAY)
    doc.issued_to = issued_to
    doc.basis = basis_text
    row = doc.payment_details[0]
    row.payment_amount = amount
    cash._recalculate_rows(doc)
    cash.settlement_type_by_contract(row)
    cash.calculate_totals(doc)
    return doc


def _cash_supplier_payment(basis_type, basis, amount, row_columns):
    doc = _new_cash_payment("supplier_payment", basis.organization, basis.currency)
    doc.counterparty = basis.counterparty
    doc.append("payment_details", {"contract": basis.contract, **row_columns})
    return _finish_cash_payment(doc, amount, _counterparty_name(basis.counterparty), _basis_text(basis_type, basis)[:250])


@frappe.whitelist()
def make_cash_payment_from_invoice(source_name):
    from beeone_app.money.doctype.payment_request.payment_request_basis import INVOICE, _invoice_remainder

    invoice = load_basis(INVOICE, source_name)
    return _cash_supplier_payment(INVOICE, invoice, _invoice_remainder(invoice), {"invoice_type": INVOICE, "invoice": invoice.name})


@frappe.whitelist()
def make_cash_payment_from_order(source_name):
    from beeone_app.money.doctype.payment_request.payment_request_basis import ORDER, _order_rows

    order = load_basis(ORDER, source_name)
    remainder = sum((frappe.utils.flt(row["amount_currency"]) for row in _order_rows(order)), 0.0)
    return _cash_supplier_payment(ORDER, order, remainder, {"order_type": ORDER, "order": order.name})


@frappe.whitelist()
def make_cash_payment_from_receipt(source_name):
    from beeone_app.money.doctype.payment_request.payment_request_basis import RECEIPT, _receipt_debt

    receipt = load_basis(RECEIPT, source_name)
    return _cash_supplier_payment(
        RECEIPT,
        receipt,
        _receipt_debt(receipt),
        {"settlement_document_type": RECEIPT, "settlement_document": receipt.name, "settlement_type": "debt"},
    )


@frappe.whitelist()
def make_cash_payment_from_request(source_name):
    """The counterparty, the contract and the balance of the request; the request goes to the row."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import OPEN_APPROVAL_STATE, payment_request_balance

    request = frappe.get_doc("Payment Request", source_name)
    if request.get("approval_state") != OPEN_APPROVAL_STATE:
        frappe.throw(f"Заявка „{request.name}“ не погоджена")
    doc = _new_cash_payment("supplier_payment", request.organization, request.currency)
    doc.counterparty = request.counterparty
    doc.append("payment_details", {"contract": request.contract, "payment_request": request.name})
    return _finish_cash_payment(
        doc, payment_request_balance(request.name), _counterparty_name(request.counterparty), request.get("payment_purpose")
    )


def _cash_customer_refund(organization, currency, counterparty, contract, amount, basis_text=None):
    doc = _new_cash_payment("customer_refund", organization, currency)
    doc.counterparty = counterparty
    doc.append("payment_details", {"contract": contract})
    return _finish_cash_payment(doc, amount, _counterparty_name(counterparty), basis_text)


@frappe.whitelist()
def make_cash_payment_from_customer_return(source_name):
    ret = load_basis("Customer Return", source_name)
    return _cash_customer_refund(
        ret.organization, ret.currency, ret.counterparty, ret.contract, ret.document_amount, _basis_text("Customer Return", ret)
    )


@frappe.whitelist()
def make_cash_payment_from_cash_receipt(source_name):
    """A receipt of the kind «Оплата від покупця» → the refund to the same counterparty, contract and amount."""
    receipt = load_basis("Cash Receipt", source_name)
    if receipt.get("operation_kind") != "customer_payment":
        frappe.throw("Введення на підставі доступне лише для виду «Оплата від покупця»")
    rows = receipt.get("payment_details") or []
    contract = rows[0].get("contract") if rows else None
    return _cash_customer_refund(
        receipt.organization, receipt.currency, receipt.counterparty, contract, receipt.document_amount
    )


# ---------------------------------------------------------------- GRO-134: on the basis of a Cash Payment, and the automatic creation
# Source: docs/гроші/видаток-з-каси.md («Введення на підставі»: «На підставі цього створюється», «створюється
# автоматично»); the automatic part is А2 of docs/роздріб/службове-внесення-видача.md.

CASH_PAYMENT_BASIS_SOURCE = "Cash Payment"
CASH_PAYMENT_TARGETS = (
    ("Cash Receipt", "Надходження в касу", "make_cash_receipt_from_cash_payment", "supplier_payment"),
    ("Expense Report", "Авансовий звіт", "make_expense_report_from_cash_payment", "advance_issue"),
)
MESSAGE_POST_FIRST = "Спочатку проведіть документ"
MESSAGE_ONLY_SUPPLIER_PAYMENT = "Введення на підставі доступне лише для виду «Оплата постачальнику»"
MESSAGE_ONLY_ADVANCE_ISSUE = "Введення на підставі доступне лише для виду «Видача під звіт»"
COLLECTION_COMMENT = "Інкасація виручки, службова видача {name}"
COLLECTION_ISSUED_TO = "Інкасація виручки"


def cash_payment_outgoing_basis_entries() -> list[dict]:
    """Rows of the platform `BASIS`: a posted Cash Payment → Cash Receipt (supplier payment), Expense Report (advance issue)."""
    return [
        {
            "source": CASH_PAYMENT_BASIS_SOURCE,
            "target": target,
            "label": label,
            "method": f"{CASH_MODULE}.{method}",
            "args": {"source_name": "{name}"},
            "submitted": 1,
            "when": {"operation_kind": kind},
        }
        for target, label, method, kind in CASH_PAYMENT_TARGETS
    ]


def _posted_cash_payment(source_name, kind, message):
    payment = frappe.get_doc(CASH_PAYMENT_BASIS_SOURCE, source_name)
    if payment.docstatus != 1:
        frappe.throw(MESSAGE_POST_FIRST)
    if payment.get("operation_kind") != kind:
        frappe.throw(message)
    return payment


@frappe.whitelist()
def make_cash_receipt_from_cash_payment(source_name):
    """A posted Cash Payment «Оплата постачальнику» → a draft Cash Receipt «Повернення від постачальника»:
    the counterparty, the contract and the amount."""
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as receipt

    payment = _posted_cash_payment(source_name, "supplier_payment", MESSAGE_ONLY_SUPPLIER_PAYMENT)
    rows = payment.get("payment_details") or []
    doc = frappe.new_doc("Cash Receipt")
    doc.operation_kind = "supplier_refund"
    doc.organization = payment.organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.cash_box = payment.cash_box
    doc.currency = payment.currency
    doc.cashier = payment.get("cashier")
    receipt._apply_rate(doc)
    doc.cash_flow_item = receipt.default_cash_flow_item("supplier_refund")
    doc.counterparty = payment.counterparty
    doc.accepted_from = _counterparty_name(payment.counterparty)
    doc.append(
        receipt.TABLE,
        {"contract": rows[0].get("contract") if rows else None, "payment_amount": round(frappe.utils.flt(payment.document_amount), 2)},
    )
    receipt._recalculate_rows(doc)
    receipt._settlement_type_by_contract(doc.get(receipt.TABLE)[0])
    receipt.calculate_totals(doc)
    return doc


@frappe.whitelist()
def make_expense_report_from_cash_payment(source_name):
    """A posted Cash Payment «Видача під звіт» → a draft Expense Report: the advance holder and the issue as the row
    of «Авансові платежі» (the issue document is this payment, the covered amount is the amount of the issue)."""
    from beeone_app.company.settings import get_setting
    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate
    from beeone_app.money.doctype.expense_report import expense_report_form as report

    payment = _posted_cash_payment(source_name, "advance_issue", MESSAGE_ONLY_ADVANCE_ISSUE)
    amount = round(frappe.utils.flt(payment.document_amount), 2)
    doc = frappe.new_doc("Expense Report")
    doc.organization = payment.organization
    doc.advance_holder = payment.advance_holder
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.currency = payment.currency or get_setting("accounting_currency")
    doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    found = get_rate(doc.currency, doc.posting_date)
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found
    doc.department = report._employee_department(payment.advance_holder) or report._main_department()
    doc.warehouse = report._user_default("warehouse")
    doc.amount_includes_vat = 1
    doc.attachments_count = 0
    doc.expense_purpose = (payment.get("basis") or "")[:250] or None
    balance, _issue_type = report._balance_of(doc, payment.name, CASH_PAYMENT_BASIS_SOURCE)
    balance = balance or amount
    doc.append(
        report.ADVANCES,
        {
            "issue_document_type": CASH_PAYMENT_BASIS_SOURCE,
            "issue_document": payment.name,
            "balance_before": balance,
            "covered_amount": balance,
        },
    )
    report.recalc_advance_totals(doc)
    return doc


def _collection_payment_name(service_doc):
    return frappe.db.get_value(
        CASH_TARGET,
        {
            "operation_kind": "to_bank",
            "comment": COLLECTION_COMMENT.format(name=service_doc.name),
            "docstatus": ["!=", 2],
            "deletion_mark": 0,
        },
        "name",
    )


def create_cash_payment_from_service_withdrawal(service_doc):
    """«Службове внесення/видача» «Видача (інкасація)» (А2): the posted Cash Payment «Здача в банк» of the cash box of the
    collection, the bank account and the amount of the withdrawal. A repeated call for the same document returns the
    payment created before. Created posted (the service document is posted by the fiscal answer)."""
    from beeone_app.money.doctype.cash_payment import cash_payment_form as cash

    existing = _collection_payment_name(service_doc)
    if existing:
        return frappe.get_doc(CASH_TARGET, existing)
    doc = _new_cash_payment("to_bank", service_doc.organization, service_doc.currency)
    doc.posting_date = service_doc.posting_date
    doc.posting_time = service_doc.get("posting_time") or doc.posting_time
    doc.cash_box = service_doc.cash_box
    values = frappe.db.get_value("Cash Box", doc.cash_box, ["currency", "cashier"], as_dict=True)
    doc.currency = (values.currency if values else None) or service_doc.currency
    doc.cashier = values.cashier if values else None
    cash._apply_rate(doc)
    doc.bank_account = service_doc.bank_account
    doc.document_amount = round(frappe.utils.flt(service_doc.amount), 2)
    doc.issued_to = COLLECTION_ISSUED_TO
    doc.comment = COLLECTION_COMMENT.format(name=service_doc.name)
    doc.insert()
    if service_doc.docstatus == 1:
        doc.submit()
    return doc


# ---------------------------------------------------------------- GRO-193: on the basis of an Expense Report
# Source: docs/гроші/авансовий-звіт.md («Введення на підставі»). Cash Payment → Expense Report is above (GRO-134);
# here are Expense Report → Cash Receipt (the remainder) and Expense Report → Cash Payment (the overspend).

EXPENSE_REPORT = "Expense Report"
MESSAGE_NO_REMAINDER = "Немає залишку для повернення"
MESSAGE_NO_OVERSPEND = "Немає перевитрати"
REMAINDER_BASIS = "Повернення залишку авансу за авансовим звітом {name} від {date}"
OVERSPEND_BASIS = "Відшкодування перевитрати за авансовим звітом {name} від {date}"


def expense_report_basis_entries() -> list[dict]:
    """Rows of the platform `BASIS`: a posted Expense Report → Cash Receipt (remainder) and Cash Payment (overspend)."""
    return [
        {
            "source": EXPENSE_REPORT,
            "target": target,
            "label": label,
            "method": f"{CASH_MODULE}.{method}",
            "args": {"source_name": "{name}"},
            "submitted": 1,
        }
        for target, label, method in (
            ("Cash Receipt", "Надходження в касу", "make_cash_receipt_from_expense_report"),
            ("Cash Payment", CASH_LABEL, "make_cash_payment_from_expense_report"),
        )
    ]


def _report_basis_text(template, report) -> str:
    return template.format(name=report.name, date=frappe.utils.getdate(report.get("posting_date")))[:250]


@frappe.whitelist()
def make_cash_receipt_from_expense_report(source_name):
    """A posted Expense Report with a remainder → a draft Cash Receipt «Від підзвітної особи» for the remainder."""
    from beeone_app.money.doctype.cash_receipt import basis as receipt_basis

    report = load_basis(EXPENSE_REPORT, source_name)
    if frappe.utils.flt(report.get("balance_total"), 2) <= 0:
        frappe.throw(MESSAGE_NO_REMAINDER)
    doc = receipt_basis.make_cash_receipt_from_expense_report(source_name)
    doc.basis = _report_basis_text(REMAINDER_BASIS, report)
    return doc


@frappe.whitelist()
def make_cash_payment_from_expense_report(source_name):
    """A posted Expense Report with an overspend → a draft Cash Payment «Видача під звіт» for the overspend."""
    from beeone_app.money.doctype.cash_payment import cash_payment_form as cash

    report = load_basis(EXPENSE_REPORT, source_name)
    balance = frappe.utils.flt(report.get("balance_total"), 2)
    if balance >= 0:
        frappe.throw(MESSAGE_NO_OVERSPEND)
    doc = _new_cash_payment("advance_issue", report.organization, report.currency)
    doc.advance_holder = report.advance_holder
    doc.issued_to = frappe.get_doc("Employee", report.advance_holder)._short_name()
    doc.basis = _report_basis_text(OVERSPEND_BASIS, report)
    doc.document_amount = round(-balance, 2)
    cash.calculate_totals(doc)
    return doc
