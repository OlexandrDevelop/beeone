# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Payment Assistant: the list «До сплати» (A1) (docs/гроші/помічник-оплати.md, GRO-356).

Three sources: debts to suppliers by the payment term, taxes and contributions by the deadline, approved payment
requests. `in_orders` is the sum of the payment orders «Підготовлено» / «Передано в банк» on the same basis;
`to_pay = debt − in_orders`; the rows with `to_pay` <= 0 are dropped. The creation of the orders (A2, GRO-357) is at
the end of the module: one order per selected row, each in its own savepoint, the failed rows go to the error journal.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import add_days, add_months, get_first_day, get_last_day, getdate, today

CENT = Decimal("0.01")
ORDER_STATES = ("prepared", "sent")
TAX_ACCOUNTS = ("641", "642", "651")
SSC_LAST_DAY = 20

# Tax Kind.code -> the charge kind of the register «Розрахунки з бюджетом»
CHARGE_KIND = {
    "vat": "vat",
    "income_tax": "income_tax",
    "pit": "pit",
    "military_levy": "military_levy",
    "ssc": "ssc_self",
    "single_tax": "single_tax",
}
TAX_CODE = {charge: code for code, charge in CHARGE_KIND.items()}
# the report kind of the calendar that fixes the deadline of a charge kind
REPORT_KIND = {
    "vat": "vat_return",
    "income_tax": "profit_return",
    "pit": "tax_calc_pit",
    "military_levy": "tax_calc_pit",
    "single_tax": "ep_llc",
}
PAYROLL_CHARGES = ("pit", "military_levy")
PERIOD_MONTHS = {"month": 1, "quarter": 3, "half_year": 6, "nine_months": 9, "year": 12}


def _d(value):
    return Decimal(str(value or 0))


def _round(value):
    return _d(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _row(source, recipient, basis, due, debt, **keys):
    return {
        "selected": 0,
        "source": source,
        "recipient": recipient,
        "basis": basis,
        "due": str(due) if due else None,
        "debt": debt,
        "in_orders": Decimal(0),
        "to_pay": debt,
        "overdue": 0,
        **keys,
    }


# ---------------------------------------------------------------- suppliers


def _document_date(doctype, name):
    if not doctype or not name or not frappe.db.exists("DocType", doctype):
        return None
    return frappe.db.get_value(doctype, name, "posting_date")


def _invoice_due_date(organization, counterparty, contract, supplier_order):
    """The payment date of the supplier invoice of the order, when there is one."""
    if not supplier_order:
        return None
    return frappe.db.get_value(
        "Supplier Invoice for Payment",
        {
            "organization": organization,
            "counterparty": counterparty,
            "supplier_order": supplier_order,
            "deletion_mark": 0,
            "due_date": ("is", "set"),
        },
        "due_date",
        order_by="posting_date desc",
    )


def supplier_rows(organization, due_date):
    from frappe.beeone.registers import query

    balances = query.balance(
        "Supplier Settlements",
        filters={"organization": organization, "settlement_type": "debt"},
        group_by=["counterparty", "contract", "settlement_document_type", "settlement_document", "supplier_order"],
        resources=["amount"],
    )
    rows = []
    for balance in balances:
        debt = _round(balance.get("amount"))
        document = balance.get("settlement_document")
        if debt <= 0 or not document:
            continue
        doc_date = _document_date(balance.get("settlement_document_type"), document)
        if not doc_date:
            continue
        due = _invoice_due_date(organization, balance["counterparty"], balance.get("contract"), balance.get("supplier_order"))
        if not due:
            days = frappe.db.get_value("Counterparty Contract", balance.get("contract"), "payment_term_days") or 0
            due = add_days(doc_date, int(days))
        if getdate(due) > getdate(due_date):
            continue
        rows.append(
            _row(
                "suppliers",
                balance["counterparty"],
                f"{balance['settlement_document_type']} {document}",
                getdate(due),
                debt,
                counterparty=balance["counterparty"],
                contract=balance.get("contract"),
                basis_document_type=balance["settlement_document_type"],
                basis_document=document,
            )
        )
    return rows


# ---------------------------------------------------------------- taxes


def _month_end_of_period(period_start, periodicity):
    months = PERIOD_MONTHS.get(periodicity) or 1
    start = getdate(period_start)
    index = (start.month - 1) // months * months
    return get_last_day(add_months(start.replace(month=index + 1, day=1), months - 1))


def _calendar_deadline(code, period_start):
    """End of the reporting period + `deadline_days` + `payment_days` of the report kind of the calendar."""
    report = REPORT_KIND.get(code)
    kind = frappe.db.get_value(
        "Report Kind", {"code": report}, ["periodicity", "deadline_days", "payment_days"], as_dict=True
    ) if report else None
    if not kind:
        return add_days(get_last_day(period_start), 20 + 10)
    end = _month_end_of_period(period_start, kind.periodicity)
    return add_days(end, int(kind.deadline_days or 0) + int(kind.payment_days or 0))


def _payout_day(organization, period_start):
    """The latest payout date of the payroll statements of the period."""
    period_start = getdate(period_start)
    return frappe.db.get_value(
        "Payroll Statement",
        {"organization": organization, "posting_date": ("between", [period_start, get_last_day(add_months(period_start, 1))])},
        "posting_date",
        order_by="posting_date desc",
    ) if frappe.db.exists("DocType", "Payroll Statement") else None


def _payroll_dates(organization, code, period_start):
    """PIT and military levy are paid on the payout day; the contribution is paid with the salary, not later than the
    20th of the next month."""
    payout = _payout_day(organization, period_start)
    last = getdate(get_last_day(period_start))
    if code == "ssc":
        limit = add_months(last.replace(day=1), 1).replace(day=SSC_LAST_DAY)
        return min(getdate(payout), limit) if payout and getdate(payout) > last else limit
    return getdate(payout) if payout else None


def tax_deadline(organization, code, period_start, stored=None):
    if stored:
        return getdate(stored)
    if code in ("ssc", *PAYROLL_CHARGES):
        due = _payroll_dates(organization, code, period_start)
        if due:
            return due
    if code == "ssc":
        return getdate(add_months(getdate(period_start).replace(day=1), 1).replace(day=SSC_LAST_DAY))
    return getdate(_calendar_deadline(code, period_start))


def _stored_deadline(organization, charge_kind, period_start):
    if not frappe.db.exists("DocType", "Budget Settlement"):
        return None
    return frappe.db.get_value(
        "Budget Settlement",
        {
            "organization": organization,
            "charge_kind": charge_kind,
            "tax_period": getdate(period_start),
            "payment_deadline": ("is", "set"),
        },
        "payment_deadline",
        order_by="payment_deadline desc",
    )


def _tax_name(code):
    return frappe.db.get_value("Tax Kind", {"code": code}, "tax_name") or code


def _ledger_balances(organization, period_start):
    """Credit balances 641, 642, 651 by tax kind at the end of the previous month minus the paid since then."""
    from beeone_app.ledger import queries

    prev_end = get_last_day(period_start)
    credit = {}
    for row in queries.balance(organization, list(TAX_ACCOUNTS), prev_end, levels=(1,)):
        if row["levels"]:
            credit[row["levels"][0]] = credit.get(row["levels"][0], Decimal(0)) - _d(row["amount"])
    paid = {}
    for row in queries.turnover(organization, list(TAX_ACCOUNTS), add_days(prev_end, 1), today(), levels=(1,)):
        if row["levels"]:
            paid[row["levels"][0]] = paid.get(row["levels"][0], Decimal(0)) + _d(row["debit"])
    return {tax: _round(amount - paid.get(tax, Decimal(0))) for tax, amount in credit.items()}


def tax_rows(organization, due_date):
    from beeone_app.ledger.policy import ledger_enabled_on

    period_start = get_first_day(add_months(today(), -1))
    entries = []  # (code, period_start, debt)
    if ledger_enabled_on(organization, today()):
        for tax, debt in _ledger_balances(organization, period_start).items():
            code = frappe.db.get_value("Tax Kind", tax, "code")
            entries.append((code, period_start, debt))
    else:
        from frappe.beeone.registers import query

        for balance in query.balance(
            "Budget Settlement",
            filters={"organization": organization},
            group_by=["charge_kind", "tax_period"],
            resources=["accrued", "paid"],
        ):
            code = TAX_CODE.get(balance["charge_kind"])
            entries.append((code, getdate(balance["tax_period"]), _round(_d(balance["accrued"]) - _d(balance["paid"]))))
    rows = []
    for code, start, debt in entries:
        if not code or debt <= 0:
            continue
        charge = CHARGE_KIND.get(code)
        due = tax_deadline(organization, code, start, _stored_deadline(organization, charge, start))
        if due > getdate(due_date):
            continue
        name = _tax_name(code)
        rows.append(
            _row(
                "taxes",
                name,
                f"{name} {start.strftime('%m.%Y')}",
                due,
                debt,
                tax=frappe.db.get_value("Tax Kind", {"code": code}, "name"),
                charge_kind=charge,
                tax_period=str(start),
            )
        )
    return rows


# ---------------------------------------------------------------- approved requests


def request_rows(organization, due_date):
    rows = []
    for request in frappe.get_all(
        "Payment Request",
        filters={
            "organization": organization,
            "approval_state": "approved",
            "deletion_mark": 0,
            "payment_date": ("<=", getdate(due_date)),
        },
        fields=["name", "counterparty", "contract", "payment_date", "document_amount", "paid_amount"],
    ):
        debt = _round(_d(request.document_amount) - _d(request.paid_amount))
        rows.append(
            _row(
                "approved_requests",
                request.counterparty,
                f"Payment Request {request.name}",
                getdate(request.payment_date),
                debt,
                counterparty=request.counterparty,
                contract=request.contract,
                basis_document_type="Payment Request",
                basis_document=request.name,
            )
        )
    return rows


# ---------------------------------------------------------------- orders already created


def orders_sums(organization):
    """Sums of the payment orders «Підготовлено» / «Передано в банк» by basis: documents and taxes."""
    orders = frappe.get_all(
        "Payment Order",
        filters={"organization": organization, "order_state": ("in", ORDER_STATES), "deletion_mark": 0},
        pluck="name",
    )
    documents, taxes = {}, {}
    if not orders:
        return documents, taxes
    for row in frappe.get_all(
        "Payment Order Detail",
        filters={"parent": ("in", orders), "parenttype": "Payment Order"},
        fields=["basis_document_type", "basis_document", "payment_amount"],
    ):
        key = (row.basis_document_type, row.basis_document)
        documents[key] = documents.get(key, Decimal(0)) + _d(row.payment_amount)
    for row in frappe.get_all(
        "Payment Order Tax",
        filters={"parent": ("in", orders), "parenttype": "Payment Order"},
        fields=["charge_kind", "tax_period", "amount"],
    ):
        key = (row.charge_kind, str(getdate(row.tax_period)) if row.tax_period else None)
        taxes[key] = taxes.get(key, Decimal(0)) + _d(row.amount)
    return documents, taxes


def apply_orders(rows, documents, taxes):
    """`in_orders`, `to_pay`, `overdue`; the rows with `to_pay` <= 0 are dropped."""
    result = []
    for row in rows:
        if row["source"] == "taxes":
            in_orders = taxes.get((row["charge_kind"], row["tax_period"]), Decimal(0))
        else:
            in_orders = documents.get((row["basis_document_type"], row["basis_document"]), Decimal(0))
        row["in_orders"] = _round(in_orders)
        row["to_pay"] = _round(row["debt"] - in_orders)
        if row["to_pay"] <= 0:
            continue
        row["overdue"] = int(bool(row["due"]) and getdate(row["due"]) < getdate(today()))
        for field in ("debt", "in_orders", "to_pay"):
            row[field] = float(row[field])
        result.append(row)
    return result


SOURCE_ROWS = {"suppliers": supplier_rows, "taxes": tax_rows, "approved_requests": request_rows}


def build_list(organization, due_date, sources):
    """The list «До сплати» of the chosen sources, ordered by the payment term."""
    rows = []
    for source in sources:
        rows.extend(SOURCE_ROWS[source](organization, due_date))
    documents, taxes = orders_sums(organization)
    rows = apply_orders(rows, documents, taxes)
    rows.sort(key=lambda r: (r["due"] or "9999-12-31", r["source"], r["recipient"] or ""))
    return rows


# ---------------------------------------------------------------- A2: creation of the payment orders (GRO-357)

PURPOSE_LIMIT = 160
TAX_KIND_CODE = "101"
BASIS_TYPES = ("Supplier Invoice for Payment", "Purchase Receipt", "Supplier Order", "Payment Request", "Sales Invoice for Payment")
TREASURY_IBAN = "UA__899998%"

MESSAGE_NO_ROWS = "Не вибрано жодного рядка"
MESSAGE_NO_RECIPIENT_ACCOUNT = "Немає рахунку одержувача"
MESSAGE_NO_CONTRACT = "Не вказано договір"
MESSAGE_NO_TAX = "Не вказано податок"
MESSAGE_NO_TAX_ACCOUNT = "У довіднику не знайдено єдиного рахунку для сплати податку «{0}»"
MESSAGE_AMOUNT = "Сума до сплати має бути більшою за нуль"
MESSAGE_ACCOUNT_CURRENCY = "Валюта рахунку одержувача відрізняється від валюти рахунку платника"
MESSAGE_TRUNCATED = "Призначення платежу для рядка {0} обрізано до {1} символів"
MESSAGE_RESULT = "Створено {0} доручень, помилок {1}"


def _fmt(value):
    return f"{float(value or 0):,.2f}".replace(",", " ").replace(".", ",")


def _text_date(value):
    return frappe.utils.formatdate(value, "dd.mm.yyyy") if value else ""


def _is_open_account(account):
    values = frappe.db.get_value("Bank Account", account, ["is_closed", "deletion_mark"]) if account else None
    return bool(values) and not any(values)


def recipient_account(counterparty, contract=None):
    """The main bank account of the counterparty when it is open, else the account of the contract or the only open one."""
    main = frappe.db.get_value("Counterparty", counterparty, "main_bank_account")
    if _is_open_account(main) and frappe.db.get_value("Bank Account", main, "owner") == counterparty:
        return main
    from beeone_app.money.doctype.payment_order.payment_order_form import _open_accounts

    if contract and frappe.get_meta("Counterparty Contract").has_field("bank_account"):
        account = frappe.db.get_value("Counterparty Contract", contract, "bank_account")
        if _is_open_account(account):
            return account
    accounts = _open_accounts(counterparty)
    return accounts[0] if len(accounts) == 1 else None


def tax_recipient(tax, organization=None):
    """The Treasury single account (art. 35¹ of the Tax Code) of the tax: an open account with the Treasury bank code
    whose title names the tax or its budget code (of the organization kind, T-2813), else the only such account.
    Returns (counterparty, account)."""
    from beeone_app.ledger.data.tax_kinds import budget_code as tax_budget_code

    tax_name = frappe.db.get_value("Tax Kind", tax, "tax_name")
    budget_code = tax_budget_code(tax, organization)
    accounts = frappe.get_all(
        "Bank Account",
        filters={"owner_type": "counterparty", "is_closed": 0, "deletion_mark": 0, "iban": ("like", TREASURY_IBAN)},
        fields=["name", "owner", "title"],
        order_by="name",
    )
    named = [
        a for a in accounts
        if a.title and ((tax_name and tax_name.lower() in a.title.lower()) or (budget_code and budget_code in a.title))
    ]
    found = named or accounts
    return (found[0].owner, found[0].name) if len(found) == 1 or named else (None, None)


def supplier_purpose(basis_type, basis, vat):
    """«Оплата за {документ} від {дата}, {ПДВ}»."""
    number = date = None
    if basis_type and basis:
        meta = frappe.get_meta(basis_type)
        values = frappe.db.get_value(basis_type, basis, ["name", "posting_date"], as_dict=True) or {}
        number, date = values.get("name"), values.get("posting_date")
        if meta.has_field("supplier_number") and frappe.db.get_value(basis_type, basis, "supplier_number"):
            number = frappe.db.get_value(basis_type, basis, "supplier_number")
            date = frappe.db.get_value(basis_type, basis, "supplier_date") or date
    text = "Оплата за"
    if number:
        text += f" № {number}"
    if date:
        text += f" від {_text_date(date)}"
    return f"{text}, " + (f"у т.ч. ПДВ {_fmt(vat)} грн" if vat > 0 else "без ПДВ")


def tax_purpose(organization, tax_name):
    """`*;101;{ЄДРПОУ / РНОКПП};{назва податку};;;` — the format of the Treasury single account."""
    org = frappe.db.get_value("Organization", organization, ["edrpou", "rnokpp"], as_dict=True) or {}
    return f"*;{TAX_KIND_CODE};{org.get('edrpou') or org.get('rnokpp') or ''};{tax_name};;;"


def _new_order(kind, organization, bank_account, to_pay):
    from beeone_app.money.doctype.payment_order import payment_order_form as form

    today_ = today()
    doc = frappe.new_doc("Payment Order")
    doc.operation_kind = kind
    doc.organization = organization
    doc.posting_date = today_
    doc.payment_date = today_
    doc.order_state = form.STATE_PREPARED
    doc.payment_priority = form.TAX_PRIORITY if kind == "tax_payment" else form.DEFAULT_PRIORITY
    doc.bank_account = bank_account
    doc.currency = frappe.db.get_value("Bank Account", bank_account, "currency")
    doc.cash_flow_item = form.default_cash_flow_item(kind)
    doc.document_amount = float(to_pay)
    doc.purpose_manual = 1
    return doc


def _supplier_order(organization, bank_account, row):
    from beeone_app.money.doctype.payment_order import payment_order_form as form

    counterparty = row.get("counterparty")
    if not counterparty:
        frappe.throw(_(MESSAGE_NO_RECIPIENT_ACCOUNT))
    contract = row.get("contract")
    if not contract:
        frappe.throw(_(MESSAGE_NO_CONTRACT))
    basis_type = row.get("basis_document_type")
    basis_type = basis_type if basis_type in BASIS_TYPES else None
    basis = row.get("basis_document") if basis_type else None
    doc = _new_order("supplier_payment", organization, bank_account, row["to_pay"])
    doc.counterparty = counterparty
    detail = doc.append(
        "payment_details",
        {"contract": contract, "basis_document_type": basis_type, "basis_document": basis, "payment_amount": float(row["to_pay"])},
    )
    form._row_vat_default(doc, detail)
    form._recalculate_row_vat(detail)
    form.calculate_payment_details_totals(doc)
    account = recipient_account(counterparty, contract)
    if not account:
        frappe.throw(_(MESSAGE_NO_RECIPIENT_ACCOUNT))
    doc.counterparty_bank_account = account
    if basis_type == "Payment Request":
        item = frappe.db.get_value("Payment Request", basis, "cash_flow_item")
        doc.cash_flow_item = item or doc.cash_flow_item
    doc.payment_purpose = supplier_purpose(basis_type, basis, float(detail.vat_amount or 0))
    return doc


def _tax_order(organization, bank_account, row):
    tax = row.get("tax")
    if not tax:
        frappe.throw(_(MESSAGE_NO_TAX))
    name = frappe.db.get_value("Tax Kind", tax, "tax_name") or tax
    counterparty, account = tax_recipient(tax, organization)
    if not account:
        frappe.throw(_(MESSAGE_NO_TAX_ACCOUNT).format(name))
    doc = _new_order("tax_payment", organization, bank_account, row["to_pay"])
    doc.counterparty = counterparty
    doc.counterparty_bank_account = account
    doc.append(
        "taxes",
        {"tax": tax, "charge_kind": row.get("charge_kind"), "tax_period": row.get("tax_period"), "amount": float(row["to_pay"])},
    )
    doc.payment_purpose = tax_purpose(organization, name)
    return doc


def _describe(row):
    return row.get("basis") or row.get("recipient") or ""


def create_order(organization, bank_account, row, index):
    """One order «Підготовлено» for a selected row; returns (name, warning)."""
    row = frappe._dict(row)
    row["to_pay"] = _round(row.get("to_pay"))
    if row["to_pay"] <= 0:
        frappe.throw(_(MESSAGE_AMOUNT))
    doc = (_tax_order if row.get("source") == "taxes" else _supplier_order)(organization, bank_account, row)
    if frappe.db.get_value("Bank Account", doc.counterparty_bank_account, "currency") != doc.currency:
        frappe.throw(_(MESSAGE_ACCOUNT_CURRENCY))
    warning = None
    if len(doc.payment_purpose) > PURPOSE_LIMIT:
        doc.payment_purpose = doc.payment_purpose[:PURPOSE_LIMIT]
        warning = _(MESSAGE_TRUNCATED).format(_describe(row), PURPOSE_LIMIT)
    doc.insert()
    return doc.name, warning


def create_orders(organization, bank_account, rows):
    """A2: the orders for the selected rows. Each order has its own savepoint; a failed row goes to the error journal and
    the others are still created. The registers are not touched. Returns the created names, the errors, the warnings and
    the final message."""
    frappe.has_permission("Payment Order", "create", throw=True)
    selected = [r for r in rows or [] if r.get("selected")]
    if not selected:
        frappe.throw(_(MESSAGE_NO_ROWS))
    created, errors, warnings = [], [], []
    for index, row in enumerate(selected, start=1):
        point = f"payment_assistant_{index}"
        frappe.db.savepoint(point)
        try:
            name, warning = create_order(organization, bank_account, row, index)
        except Exception as exc:
            frappe.db.rollback(save_point=point)
            errors.append({"row": index, "basis": _describe(row), "recipient": row.get("recipient"), "error": str(exc)})
            continue
        created.append(name)
        if warning:
            warnings.append(warning)
    return {
        "created": created,
        "errors": errors,
        "warnings": warnings,
        "message": _(MESSAGE_RESULT).format(len(created), len(errors)),
    }
