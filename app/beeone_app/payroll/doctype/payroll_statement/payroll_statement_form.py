# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Statement: behaviour of the header — creation, copy, date, organization, month, payout method,
cash box / bank account, department, basis (ZAR-078).

Source: docs/зарплата/платіжна-відомість.md (Поведінка полів › Шапка), algorithms А1, А2.
The server checks of these fields are in payroll_statement.py; the filling of the rows is ZAR-080,
the minimal А1/А2 refill here only serves the «refill after confirmation» reactions of the header.
"""

from collections import Counter

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.payroll import settlements
from beeone_app.payroll.formdoc import set_value, append_row

DOCTYPE = "Payroll Statement"
TABLE = "employees"

CASH = "cash"
CARD = "card"
ACCOUNT_TYPE = {CASH: "Cash Box", CARD: "Bank Account"}

CONFIRM_ORGANIZATION = "Очистити список „Працівники“?"
CONFIRM_DEPARTMENT = "Перезаповнити список „Працівники“ за боргом?"
CONFIRM_BASIS = "Перезаповнити список „Працівники“ за нарахуванням?"

MESSAGE_DEPARTMENT = "Структурна одиниця „{значення}“ не є підрозділом"
MESSAGE_BASIS = "Нарахування „{значення}“ не проведено"
MESSAGE_CASH_ACCOUNT = "Каса / рахунок „{значення}“ не підходить способу виплати"


def _rows(doc):
    return list(doc.get(TABLE) or [])


def month_start(value):
    return frappe.utils.get_first_day(frappe.utils.getdate(value))


def _previous_month_start():
    return frappe.utils.add_months(month_start(frappe.utils.today()), -1)


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _user_organization():
    from beeone_app.company.settings import get_setting

    return _user_default("organization") or get_setting("default_organization")


def _organization_boxes(organization):
    if not organization:
        return []
    filters = {"organization": organization, "deletion_mark": 0}
    currency = _accounting_currency()
    if currency:
        filters["currency"] = currency
    return frappe.get_all("Cash Box", filters=filters, pluck="name")


def _organization_accounts(organization):
    if not organization:
        return []
    filters = {"owner_type": "organization", "owner": organization, "deletion_mark": 0, "is_closed": 0}
    currency = _accounting_currency()
    if currency:
        filters["currency"] = currency
    return frappe.get_all("Bank Account", filters=filters, pluck="name")


def default_cash_account(organization, method):
    """The default cash box of the organization (cash) or its main bank account (card); None if there is none."""
    if not organization or method not in ACCOUNT_TYPE:
        return None
    if method == CASH:
        candidates = _organization_boxes(organization)
        main = frappe.db.get_value("Organization", organization, "main_cash_box")
        own = _user_default("cash_box")
    else:
        candidates = _organization_accounts(organization)
        main = frappe.db.get_value("Organization", organization, "main_bank_account")
        own = _user_default("bank_account")
    for name in (main, own):
        if name in candidates:
            return name
    return candidates[0] if len(candidates) == 1 else None


def _set_default_cash_account(doc):
    method = doc.get("payout_method")
    doc.cash_account_type = ACCOUNT_TYPE.get(method)
    doc.cash_account = default_cash_account(doc.get("organization"), method)


def _clear_cash_account(doc):
    doc.cash_account = None
    doc.cash_account_type = ACCOUNT_TYPE.get(doc.get("payout_method"))


# ---------------------------------------------------------------- filling the rows (А1, А2; the full filling is ZAR-080)


def _employee_values(employee):
    return frappe.db.get_value("Employee", employee, ["payout_method", "iban", "title"], as_dict=True) or frappe._dict()


def _balance(doc, employee):
    if not (doc.get("organization") and doc.get("pay_period") and employee):
        return 0.0
    if doc.get('statement_kind') == 'deposited' and doc.get('payroll_deposit'):
        from beeone_app.payroll.deposits import available

        return float(available(frappe.get_doc('Payroll Deposit', doc.payroll_deposit)).get(employee, 0))
    date = doc.get("posting_date") or frappe.utils.today()
    return float(settlements.debt_for(employee, doc.pay_period, date, doc.organization))


def _reread_balance(doc):
    """`balance` of the rows is read again from «Розрахунки з персоналом» on the date of the document."""
    for row in _rows(doc):
        row.balance = _balance(doc, row.get("employee"))


def _set_rows(doc, items):
    set_value(doc, TABLE, [])
    for employee, amount in items:
        values = _employee_values(employee)
        append_row(doc,
            TABLE,
            {
                "employee": employee,
                "balance": _balance(doc, employee),
                "amount": amount,
                "iban": values.iban if doc.get("payout_method") == CARD else None,
                "paid": 0,
            },
        )


def refill_by_debt(doc):
    """А1: the employees of the organization (and the department) with the payout method of the document."""
    if not (doc.get("organization") and doc.get("pay_period")):
        return set_value(doc, TABLE, [])
    filters = {"organization": doc.organization, "deletion_mark": 0, "payout_method": doc.get("payout_method")}
    if doc.get("department"):
        filters["department"] = doc.department
    items = []
    for employee in frappe.get_all("Employee", filters=filters, pluck="name", order_by="title asc"):
        balance = _balance(doc, employee)
        if balance > 0:
            items.append((employee, balance))
    _set_rows(doc, items)


def refill_by_accrual(doc):
    """А2: the employees of the basis with net_pay > 0, the amount is net_pay less what is already paid for the month."""
    basis = doc.get("payroll_accrual")
    if not basis:
        return
    items = []
    for total in frappe.get_doc("Payroll Accrual", basis).get("employee_totals") or []:
        net_pay = float(total.get("net_pay") or 0)
        if net_pay > 0:
            items.append((total.employee, round(min(net_pay, max(_balance(doc, total.employee), 0.0)), 2)))
    _set_rows(doc, items)


def basis_payout_method(accrual):
    """The most frequent payout method among the employees of the basis; a tie gives «cash»."""
    employees = [t.employee for t in frappe.get_doc("Payroll Accrual", accrual).get("employee_totals") or []]
    counts = Counter(
        frappe.db.get_value("Employee", e, "payout_method") for e in employees if e
    )
    counts.pop(None, None)
    counts.pop("", None)
    if not counts:
        return CASH
    top = counts.most_common()
    if len(top) > 1 and top[0][1] == top[1][1]:
        return CASH
    return top[0][0]


def _apply_basis(doc):
    values = frappe.db.get_value(
        "Payroll Accrual", doc.payroll_accrual, ["organization", "pay_period", "department"], as_dict=True
    )
    if not values:
        return
    doc.organization = values.organization
    doc.pay_period = month_start(values.pay_period)
    doc.department = values.department


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_payroll_statement(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.pay_period = _previous_month_start()
    doc.payout_method = CASH
    doc.department = None
    doc.comment = None
    doc.state = "draft"
    # on the basis of a payroll accrual the header comes from it
    if doc.get("payroll_accrual"):
        _apply_basis(doc)
        doc.payout_method = basis_payout_method(doc.payroll_accrual)
    _set_default_cash_account(doc)


@on_copy(DOCTYPE)
def on_copy_payroll_statement(doc, source):
    # the number is assigned at the first save; the author is the current user, the comment is empty
    doc.name = None
    doc.owner = frappe.session.user
    doc.comment = None
    doc.state = "draft"
    doc.paid_amount = 0
    for row in _rows(doc):
        row.paid = 0


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _reread_balance(doc)


@on_change(DOCTYPE, "pay_period")
def on_change_pay_period(doc, row=None):
    if doc.get("pay_period"):
        doc.pay_period = month_start(doc.pay_period)
    _reread_balance(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = doc.get("organization")
    if doc.get("cash_account"):
        allowed = _organization_boxes(organization) if doc.get("payout_method") == CASH else _organization_accounts(organization)
        if doc.cash_account not in allowed:
            doc.cash_account = None
    if _rows(doc):
        confirm(CONFIRM_ORGANIZATION, key="clear_employees")
        set_value(doc, TABLE, [])


@on_change(DOCTYPE, "payout_method")
def on_change_payout_method(doc, row=None):
    _clear_cash_account(doc)
    _set_default_cash_account(doc)
    mismatched = [
        r.idx for r in _rows(doc) if _employee_values(r.get("employee")).payout_method != doc.get("payout_method")
    ]
    if mismatched:
        frappe.msgprint(
            "Співробітники з іншим способом виплати в рядках: " + ", ".join(str(n) for n in mismatched),
            indicator="orange",
        )
    # the iban column is shown for «card» only (client); the values of other methods are not kept
    if doc.get("payout_method") != CARD:
        for r in _rows(doc):
            r.iban = None


@on_change(DOCTYPE, "department")
def on_change_department(doc, row=None):
    confirm(CONFIRM_DEPARTMENT, key="refill_by_department")
    refill_by_debt(doc)


@on_change(DOCTYPE, "payroll_accrual")
def on_change_payroll_accrual(doc, row=None):
    if not doc.get("payroll_accrual"):
        return
    confirm(CONFIRM_BASIS, key="refill_by_basis")
    old_method = doc.get("payout_method")
    _apply_basis(doc)
    doc.payout_method = basis_payout_method(doc.payroll_accrual)
    if doc.payout_method != old_method or not doc.get("cash_account"):
        _set_default_cash_account(doc)
    refill_by_accrual(doc)


# ---------------------------------------------------------------- rows (ZAR-079)


@on_change(DOCTYPE, "employees.employee")
def on_change_employee(doc, row=None):
    if row is None:
        return
    employee = row.get("employee")
    balance = _balance(doc, employee)
    row.balance = balance
    row.amount = balance if balance > 0 else 0
    row.iban = _employee_values(employee).iban if employee and doc.get("payout_method") == CARD else None
    row.paid = 0


@on_change(DOCTYPE, "employees.amount")
def on_change_amount(doc, row=None):
    if row is None:
        return
    row.amount = limit_amount(row.get("amount"), row.get("balance"))


def limit_amount(amount, balance):
    """The amount to pay is limited to 0 … balance; the approval check of the excess is ZAR-083."""
    return round(min(max(float(amount or 0), 0.0), max(float(balance or 0), 0.0)), 2)


def recalculate_state(doc):
    """`state` of an approved statement follows `paid_amount`; a draft stays a draft."""
    if doc.get("state") in (None, "", "draft"):
        return
    paid, total = float(doc.get("paid_amount") or 0), float(doc.get("total_amount") or 0)
    doc.state = "approved" if paid <= 0 else "paid" if paid >= total else "partially_paid"


@totals(DOCTYPE)
def calc_payroll_statement_totals(doc):
    if doc.get("statement_kind") == "contributions":
        # «Перерахування внесків (ЄСВ)»: one amount, no employees; the transfer is a payment to the budget
        doc.total_amount = round(float(doc.get("contributions_amount") or 0), 2)
        recalculate_state(doc)
        return
    rows = _rows(doc)
    doc.total_amount = round(sum(float(r.get("amount") or 0) for r in rows), 2)
    doc.paid_amount = round(sum(float(r.get("paid") or 0) for r in rows), 2)
    recalculate_state(doc)


# ---------------------------------------------------------------- choices


def _employee_choice_names(doc):
    """Employees of the organization: working, or dismissed with a debt for the month on the date of the document."""
    organization = doc.get("organization")
    if not organization:
        return []
    names = []
    for e in frappe.get_all(
        "Employee", filters={"organization": organization, "state": ["in", ["working", "dismissed"]]}, fields=["name", "state"]
    ):
        if e.state == "working" or (doc.get("pay_period") and _balance(doc, e.name) != 0):
            names.append(e.name)
    return names


@choice(DOCTYPE, "employees.employee", message="Співробітник „{значення}“ не підходить для відомості")
def employee_choice(doc, row=None):
    taken = [r.get("employee") for r in _rows(doc) if r is not row and r.get("employee")]
    names = [n for n in _employee_choice_names(doc) if n not in taken]
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "cash_account", message=MESSAGE_CASH_ACCOUNT)
def cash_account_choice(doc, row=None):
    method = doc.get("payout_method")
    organization = doc.get("organization")
    names = _organization_boxes(organization) if method == CASH else _organization_accounts(organization)
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "department", message=MESSAGE_DEPARTMENT)
def department_choice(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}


@choice(DOCTYPE, "payroll_accrual", message=MESSAGE_BASIS)
def payroll_accrual_choice(doc, row=None):
    return {"docstatus": 1, "organization": doc.get("organization") or ""}
