# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for the money subsystem."""

import frappe


def make_cash_flow_item(
    title=None,
    direction=None,
    is_group=False,
    parent_item=None,
    cash_flow_activity="operating",
    **values,
):
    """Create and save a Cash Flow Item for tests; the title is unique unless given (titles are unique in a group)."""
    from beeone_app.tests.factories import make_tag

    data = {
        "doctype": "Cash Flow Item",
        "title": title or f"Cash Flow Item {make_tag()}",
        "is_group": int(bool(is_group)),
        "parent_item": parent_item,
        "cash_flow_activity": None if is_group else cash_flow_activity,
        "deletion_mark": 0,
    }
    if not is_group and direction is not None:
        data["direction"] = direction
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_acquiring_terminal(**values):
    """Create and save an Acquiring Terminal: a new organization, its bank account and a legal-entity acquirer.

    The currency is taken from the bank account; the title is unique.
    """
    from beeone_app.tests.factories.company import make_bank_account, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty

    organization = values.get("organization") or make_organization().name
    bank_account = values.get("bank_account") or make_bank_account(owner=organization).name
    data = {
        "doctype": "Acquiring Terminal",
        "title": "Термінал " + frappe.generate_hash(length=10),
        "organization": organization,
        "acquirer": values.get("acquirer") or make_counterparty(counterparty_kind="legal_entity").name,
        "bank_account": bank_account,
        "currency": frappe.db.get_value("Bank Account", bank_account, "currency"),
        "commission_withheld": 1,
        "deletion_mark": 0,
    }
    data.update(values)
    percents = ("commission_percent", "commission_percent_debit", "commission_percent_credit")
    if any(float(data.get(field) or 0) > 0 for field in percents) and not data.get("commission_expense_item"):
        # a commission needs its expense item: «Вкажіть статтю витрат на комісію» (GRO-003 checks)
        from beeone_app.tests.factories.finance import make_income_expense_item

        data["commission_expense_item"] = make_income_expense_item().name
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc



def make_cash_payment_detail(**values):
    """A row of the table «Розшифровка платежу» as a dict: debt of 100 under the given or a new supplier contract."""
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

    row = {
        "settlement_type": "debt",
        "settlement_rate": 1,
        "settlement_multiplicity": 1,
        "payment_amount": 100,
        "vat_amount": 0,
    }
    row.update(values)
    if not row.get("contract"):
        row["contract"] = make_counterparty_contract(
            counterparty=make_counterparty(is_supplier=1).name, contract_kind="with_supplier"
        ).name
    row.setdefault("settlement_amount", row["payment_amount"])
    return row


def make_cash_payment(**values):
    """Create and save a supplier_payment of 15.03.2026 with one detail row.

    A new organization and a cash box of it unless given; the currency is taken from the box. For the other
    kinds of operation the fields of the kind are filled with new records unless given.
    """
    from beeone_app.tests.factories.company import make_bank_account, make_cash_box, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
    from beeone_app.tests.factories.payroll import make_employee, make_payroll_statement

    kind = values.get("operation_kind", "supplier_payment")
    organization = values.get("organization") or make_organization().name
    box = values.get("cash_box") or make_cash_box(organization=organization).name
    currency = frappe.db.get_value("Cash Box", box, "currency")
    data = {
        "doctype": "Cash Payment",
        "posting_date": "2026-03-15",
        "posting_time": "10:00:00",
        "operation_kind": kind,
        "organization": organization,
        "cash_box": box,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "cash_flow_item": values.get("cash_flow_item") or make_cash_flow_item(direction="payment").name,
        "issued_to": "Петренко П. П.",
    }
    if kind in ("supplier_payment", "customer_refund"):
        if "counterparty" not in values:
            data["counterparty"] = make_counterparty(is_supplier=1).name
        counterparty = values.get("counterparty") or data.get("counterparty")
        if "payment_details" not in values and counterparty:
            contract = make_counterparty_contract(
                counterparty=counterparty,
                organization=organization,
                contract_kind="with_supplier" if kind == "supplier_payment" else "with_customer",
            ).name
            data["payment_details"] = [make_cash_payment_detail(contract=contract)]
    elif kind == "advance_issue":
        data["advance_holder"] = make_employee(organization=organization).name
    elif kind == "payroll":
        data["payroll_sheet"] = make_payroll_statement(organization=organization).name
    elif kind == "to_bank":
        data["bank_account"] = make_bank_account(owner=organization).name
    elif kind == "other":
        data["income_expense_item"] = make_income_expense_item().name
        data["business_line"] = make_business_line().name
    data.update(values)
    rows = data.get("payment_details") or []
    if "document_amount" not in data:
        data["document_amount"] = sum(float(row["payment_amount"]) for row in rows) or 100
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_cash_receipt_payment_detail(**values):
    """A row of the table «Розшифровка платежу» of Cash Receipt as a dict: debt of 100 under the given or a new customer contract."""
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

    row = {
        "settlement_type": "debt",
        "settlement_rate": 1,
        "settlement_multiplicity": 1,
        "payment_amount": 100,
        "vat_amount": 0,
    }
    row.update(values)
    if not row.get("contract"):
        row["contract"] = make_counterparty_contract(
            counterparty=make_counterparty(is_customer=1).name, contract_kind="with_customer"
        ).name
    row.setdefault("settlement_amount", row["payment_amount"])
    return row


def make_cash_receipt(**values):
    """Create and save a customer_payment of 15.03.2026 with one detail row.

    `kind` is the operation kind (also accepted as `operation_kind`). A new organization and a cash box of it
    unless given; the currency is taken from the box. The fields of the kind are filled with new records unless
    given; `other` gets an income item; `advance_holder_return` switches on the accounting of advance holders.
    """
    from beeone_app.tests.factories.company import enable_options, make_bank_account, make_cash_box, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
    from beeone_app.tests.factories.payroll import make_employee

    values = dict(values)
    kind = values.pop("kind", None) or values.get("operation_kind", "customer_payment")
    values["operation_kind"] = kind
    organization = values.get("organization") or make_organization().name
    box = values.get("cash_box") or make_cash_box(organization=organization).name
    currency = frappe.db.get_value("Cash Box", box, "currency")
    data = {
        "doctype": "Cash Receipt",
        "posting_date": "2026-03-15",
        "posting_time": "10:00:00",
        "operation_kind": kind,
        "organization": organization,
        "cash_box": box,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "cash_flow_item": values.get("cash_flow_item") or make_cash_flow_item(direction="receipt").name,
        "accepted_from": "Петренко П. П.",
    }
    if kind in ("customer_payment", "supplier_refund"):
        if "counterparty" not in values:
            data["counterparty"] = make_counterparty(
                is_customer=int(kind == "customer_payment"), is_supplier=int(kind == "supplier_refund")
            ).name
        counterparty = values.get("counterparty") or data.get("counterparty")
        if "payment_details" not in values and counterparty:
            contract = make_counterparty_contract(
                counterparty=counterparty,
                organization=organization,
                contract_kind="with_customer" if kind == "customer_payment" else "with_supplier",
            ).name
            data["payment_details"] = [make_cash_receipt_payment_detail(contract=contract)]
    elif kind == "advance_holder_return":
        enable_options("use_advance_holders")
        data["advance_holder"] = make_employee(organization=organization).name
    elif kind == "from_bank":
        data["bank_account"] = make_bank_account(owner=organization).name
    elif kind == "other":
        data["income_expense_item"] = make_income_expense_item(
            item_kind="income", expense_class=None, expense_element=None
        ).name
        data["business_line"] = make_business_line().name
    data.update(values)
    rows = data.get("payment_details") or []
    if "document_amount" not in data:
        data["document_amount"] = sum(float(row["payment_amount"]) for row in rows) or 100
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_cash_limit(**values):
    """Create and save a Cash Limit record (business, 10000 from 2030-01-01 unless given)."""
    data = {"doctype": "Cash Limit", "period_start": "2030-01-01", "counterparty_type": "business", "limit_amount": 10000}
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def post_cash_balance(
    organization,
    cash_kind,
    cash_account,
    currency,
    amount_currency,
    amount=None,
    kind="receipt",
    date=None,
    cash_flow_item=None,
    counterparty=None,
):
    """Post one movement into «Cash Balance» by a test registrar and return the registrar.

    `kind` is 'receipt' (Прихід) or 'expense' (Видаток): the resources are stored with a minus sign for an expense.
    `amount` is `amount_currency` by default. The row goes through the register controller (`validate`), which fills
    `cash_account_type` from `cash_kind` and rejects an account of another kind.
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.utils import get_datetime, getdate

    from beeone_app.tests.factories.inventory import put_record

    values = {
        "organization": organization,
        "cash_kind": cash_kind,
        "cash_account": cash_account,
        "currency": currency,
        "amount_currency": amount_currency,
        "amount": amount_currency if amount is None else amount,
        "cash_flow_item": cash_flow_item,
        "counterparty": counterparty,
    }
    doc = frappe.get_doc({"doctype": "Cash Balance", **values})
    doc.validate()
    values["cash_account_type"] = doc.cash_account_type
    moment = None
    if date:
        day = getdate(date)
        moment = Moment(day, timedelta(0), get_datetime(day), "")
    return put_record("Cash Balance", kind, moment=moment, **values)


def make_bank_statement_line(
    bank_account=None, amount=100, operation_date="2026-03-15", external_id=None, line_state="new", **values
):
    """Create and save a line of a bank statement as the exchange processing does (sets `frappe.flags.bank_import`).

    A new bank account unless given; the currency is taken from the account, the external id is unique.
    """
    from beeone_app.tests.factories.company import make_bank_account

    frappe.flags.bank_import = True
    account = bank_account or make_bank_account().name
    data = {
        "doctype": "Bank Statement Line",
        "bank_account": account,
        "operation_date": operation_date,
        "amount": amount,
        "currency": frappe.db.get_value("Bank Account", account, "currency"),
        "external_id": external_id or "ext-" + frappe.generate_hash(length=12),
        "line_state": line_state,
    }
    data.update(values)
    if line_state == "posted" and not data.get("document"):
        # «Стан „Створено документ“ можливий лише з документом»: a document of the account by the sign of the amount
        organization = frappe.db.get_value("Bank Account", account, "owner")
        make = make_bank_receipt if float(amount or 0) > 0 else make_bank_payment
        data["document_type"] = "Bank Receipt" if float(amount or 0) > 0 else "Bank Payment"
        data["document"] = make(organization=organization, bank_account=account).name
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def post_payment_calendar(
    organization,
    planning_document,
    payment_date,
    direction="receipt",
    amount_currency=0,
    amount=None,
    currency=None,
    cash_flow_item=None,
    counterparty=None,
    contract=None,
    kind="receipt",
    planning_document_type="Customer Order",
):
    """Post one movement into «Payment Calendar» by a test registrar and return the registrar.

    `direction` is the dimension «Напрям платежу» (`receipt` / `payment`); `kind` is the movement of the register:
    'receipt' (Прихід — the payment is planned) or 'expense' (Видаток — the plan is paid off, the resources are
    stored with a minus sign). `amount` is `amount_currency` by default; `currency` is the accounting currency (UAH)
    by default.
    """
    from beeone_app.tests.factories.company import make_currency
    from beeone_app.tests.factories.inventory import put_record

    values = {
        "organization": organization,
        "payment_date": payment_date,
        "direction": direction,
        "cash_flow_item": cash_flow_item,
        "counterparty": counterparty,
        "contract": contract,
        "planning_document_type": planning_document_type,
        "planning_document": planning_document,
        "currency": currency or make_currency("UAH").name,
        "amount_currency": amount_currency,
        "amount": amount_currency if amount is None else amount,
    }
    return put_record("Payment Calendar", kind, **values)


def post_advance_settlement(
    organization,
    employee,
    currency,
    settlement_document,
    amount_currency,
    amount=None,
    kind="receipt",
    date=None,
):
    """Post one movement into «Advance Holder Settlements» by a test registrar and return the registrar.

    `kind` is 'receipt' (Прихід, видача під звіт) or 'expense' (Видаток, погашення); the resources of an expense are
    stored with a minus sign. `amount` is `amount_currency` by default. The type of the settlement document is found
    by its name among the allowed types.
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.utils import get_datetime, getdate

    from beeone_app.tests.factories.inventory import put_record

    document_type = next(
        (
            doctype
            for doctype in ("Cash Payment", "Bank Payment", "Expense Report", "Opening Balance Entry")
            if frappe.db.exists("DocType", doctype) and frappe.db.exists(doctype, settlement_document)
        ),
        None,
    )
    if not document_type:
        raise ValueError(f"settlement document {settlement_document!r} is not a document of an allowed type")
    moment = None
    if date:
        day = getdate(date)
        moment = Moment(day, timedelta(0), get_datetime(day), "")
    return put_record(
        "Advance Holder Settlements",
        kind,
        moment=moment,
        organization=organization,
        employee=employee,
        currency=currency,
        settlement_document_type=document_type,
        settlement_document=settlement_document,
        amount_currency=amount_currency,
        amount=amount_currency if amount is None else amount,
    )


def make_bank_payment(**values):
    """Create and save a Bank Payment of kind «other» of 15.03.2026 for 100 UAH.

    A new organization and a UAH bank account of it unless given; the currency is taken from the account.
    """
    from beeone_app.tests.factories.company import make_bank_account, make_organization
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    organization = values.get("organization") or make_organization().name
    account = values.get("bank_account") or make_bank_account(owner=organization).name
    data = {
        "doctype": "Bank Payment",
        "posting_date": "2026-03-15",
        "posting_time": "10:00:00",
        "operation_kind": "other",
        "organization": organization,
        "bank_account": account,
        "currency": frappe.db.get_value("Bank Account", account, "currency"),
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "cash_flow_item": values.get("cash_flow_item") or make_cash_flow_item(direction="payment").name,
        "income_expense_item": make_income_expense_item().name,
        "business_line": make_business_line().name,
        "payment_purpose": "Комісія банку",
        "document_amount": 100,
    }
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_payment_order(**values):
    """Create and save a Payment Order of kind «other» of 15.03.2026 for 100 UAH.

    A new organization with a UAH payer account and a new counterparty with a UAH account unless given; the currency
    is taken from the payer account.
    """
    from beeone_app.tests.factories.company import make_bank_account, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty

    organization = values.get("organization") or make_organization().name
    account = values.get("bank_account") or make_bank_account(owner=organization).name
    counterparty = values.get("counterparty") or make_counterparty().name
    recipient = values.get("counterparty_bank_account") or make_bank_account(
        owner=counterparty, owner_type="counterparty"
    ).name
    data = {
        "doctype": "Payment Order",
        "posting_date": "2026-03-15",
        "operation_kind": "other",
        "organization": organization,
        "bank_account": account,
        "currency": frappe.db.get_value("Bank Account", account, "currency"),
        "counterparty": counterparty,
        "counterparty_bank_account": recipient,
        "cash_flow_item": values.get("cash_flow_item") or make_cash_flow_item(direction="payment").name,
        "document_amount": 100,
        "payment_purpose": "Тест",
        "payment_priority": "5",
        "order_state": "prepared",
    }
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_bank_receipt(**values):
    """Create and save a customer_payment Bank Receipt of 15.03.2026 for 100 UAH with one payment_details row; not posted.

    `kind` is the operation kind (also accepted as `operation_kind`). A new organization and a UAH bank account of it
    unless given; the currency is taken from the account. The fields of the kind are filled with new records unless
    given; `from_acquirer` gets one acquiring_details row of 100, `loan_received` a new Loan of the organization,
    `currency_sale` an account of the organization in a new currency, `other` an income item.
    """
    from beeone_app.tests.factories.company import make_bank_account, make_cash_box, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    values = dict(values)
    kind = values.pop("kind", None) or values.get("operation_kind", "customer_payment")
    organization = values.get("organization") or make_organization().name
    account = values.get("bank_account") or make_bank_account(owner=organization).name
    data = {
        "doctype": "Bank Receipt",
        "posting_date": "2026-03-15",
        "posting_time": "10:00:00",
        "operation_kind": kind,
        "organization": organization,
        "bank_account": account,
        "currency": frappe.db.get_value("Bank Account", account, "currency"),
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "cash_flow_item": values.get("cash_flow_item") or make_cash_flow_item(direction="receipt").name,
    }
    if kind in ("customer_payment", "supplier_refund"):
        if "counterparty" not in values:
            data["counterparty"] = make_counterparty(
                is_customer=int(kind == "customer_payment"), is_supplier=int(kind == "supplier_refund")
            ).name
        counterparty = values.get("counterparty") or data.get("counterparty")
        if "payment_details" not in values and counterparty:
            contract = make_counterparty_contract(
                counterparty=counterparty,
                organization=organization,
                contract_kind="with_customer" if kind == "customer_payment" else "with_supplier",
            ).name
            data["payment_details"] = [make_cash_receipt_payment_detail(contract=contract)]
    elif kind == "from_acquirer":
        data["acquiring_terminal"] = make_acquiring_terminal(organization=organization, bank_account=account).name
        data["acquiring_details"] = [
            {"payments_amount": 100, "commission_amount": 0, "credited_amount": 100}
        ]
    elif kind == "collection":
        data["cash_box"] = make_cash_box(organization=organization).name
    elif kind == "loan_received":
        # docs «Кредит (позика)»: the lender and the contract of the loan
        lender = values.get("counterparty") or make_counterparty(counterparty_kind="legal_entity").name
        contract = make_counterparty_contract(
            counterparty=lender, organization=organization, contract_kind="other", settlement_currency=data["currency"]
        ).name
        data["loan"] = make_loan(lender=lender, contract=contract).name
        data["counterparty"] = lender
        data["loan_contract"] = contract
    elif kind == "currency_sale":
        # the account of the sold currency is in another currency than the credited one
        data["currency_account"] = make_bank_account(owner=organization, currency=make_currency().name).name
        data["currency_amount"] = 100
    elif kind == "other":
        data["income_expense_item"] = make_income_expense_item(
            item_kind="income", expense_class=None, expense_element=None
        ).name
        data["business_line"] = make_business_line().name
    data.update(values)
    data["operation_kind"] = kind
    rows = data.get("payment_details") or []
    if "document_amount" not in data:
        data["document_amount"] = sum(float(row["payment_amount"]) for row in rows) or 100
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_loan(**values):
    """Create and save a Loan «Кредит банку» of 100 000,00 UAH: a new lender and its contract of kind «Інше».

    The organization and the currency are taken from the contract.
    """
    from beeone_app.tests.factories.company import make_currency
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract

    lender = values.get("lender") or make_counterparty(counterparty_kind="legal_entity").name
    contract = values.get("contract") or make_counterparty_contract(
        counterparty=lender, contract_kind="other", settlement_currency=make_currency("UAH").name
    ).name
    data = {
        "doctype": "Loan",
        "loan_title": "Кредит " + frappe.generate_hash(length=10),
        "lender": lender,
        "contract": contract,
        "organization": frappe.db.get_value("Counterparty Contract", contract, "organization"),
        "currency": frappe.db.get_value("Counterparty Contract", contract, "settlement_currency"),
        "loan_kind": "bank_credit",
        "term_kind": "short_term",
        "principal": 100000,
        "start_date": "2026-03-15",
        "deletion_mark": 0,
    }
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_loan_interest_accrual(**values):
    """Create and save a draft Loan Interest Accrual (GRO-340) with one row for a new loan.

    The organization is taken from the loan; the header and the rows may be overridden.
    """
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    rows = values.pop("loans", None)
    if rows is None:
        loan = make_loan()
        values.setdefault("organization", loan.organization)
        rows = [{"loan": loan.name, "amount_currency": 1000}]
    data = {
        "doctype": "Loan Interest Accrual",
        "posting_date": "2026-03-31",
        "posting_time": "23:59:00",
        "reflect_in_ledger": 1,
        "income_expense_item": make_income_expense_item().name,
        "business_line": make_business_line().name,
        "loans": rows,
    }
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc
