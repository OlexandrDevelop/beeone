"""GRO-347 report structure, GRO-348 rows and columns: Loans Report (1C: ОСВ по рахунках 50, 60, 684; HiveBooks ua_loans_report).

Source of truth: docs/гроші/звіт-кредити-і-позики.md, "Параметри і відбори". This module holds the
filter contract, the defaults and the server checks; the rows, columns and UAH group totals (GRO-348) are below; variants, drill-down and
layout belong to the next tasks.
"""

import frappe
from frappe.utils import add_days, flt, getdate, today

from hivefirm.money.loans import interest_balance, principal_balance

LOAN_KINDS = ("bank_credit", "loan", "repayable_aid")

MESSAGE_PERIOD_REQUIRED = "Вкажіть період звіту"
MESSAGE_PERIOD_ORDER = "Дата початку періоду пізніша за дату кінця"
MESSAGE_ORGANIZATION_REQUIRED = "Вкажіть організацію"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_LOAN_KIND = "Невірний вид кредиту"


def get_default_filters():
    """Default parameters: the main organization, the current year to date, open loans only."""
    from hivefirm.company.settings import get_setting

    current = getdate(today())
    return {
        "organization": get_setting("default_organization") or None,
        "date_from": current.replace(month=1, day=1),
        "date_to": current,
        "open_only": 1,
    }


def _allowed_organizations():
    """The organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    if not entries:
        return None
    return [entry.get("doc") for entry in entries]


def validate_filters(filters):
    """Server check of the parameters: required ones, period order, loan kind, organization access, loan choice."""
    from hivefirm.money.report.loans_report.loans_report_form import validate_loan

    filters = frappe._dict(filters or {})
    if not filters.get("organization"):
        frappe.throw(MESSAGE_ORGANIZATION_REQUIRED)
    if not filters.get("date_from") or not filters.get("date_to"):
        frappe.throw(MESSAGE_PERIOD_REQUIRED)
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(MESSAGE_PERIOD_ORDER)
    if filters.get("loan_kind") and filters.loan_kind not in LOAN_KINDS:
        frappe.throw(MESSAGE_LOAN_KIND)
    allowed = _allowed_organizations()
    if allowed is not None and filters.organization not in allowed:
        frappe.throw(MESSAGE_ORGANIZATION)
    validate_loan(filters)
    return filters


MONEY_COLUMNS = (
    ("principal_opening", "Тіло на початок"),
    ("received", "Отримано"),
    ("repaid", "Погашено тіла"),
    ("principal_closing", "Тіло на кінець"),
    ("interest_accrued", "Нараховано відсотків"),
    ("interest_paid", "Сплачено відсотків"),
    ("interest_due", "Борг за відсотками"),
)


def get_columns(filters=None):
    columns = [
        {"fieldname": "label", "label": "Кредитор / кредит", "fieldtype": "Data", "width": 300},
        {"fieldname": "currency", "label": "Валюта", "fieldtype": "Link", "options": "Currency", "width": 80},
        {"fieldname": "annual_rate", "label": "Ставка, %", "fieldtype": "Float", "precision": 4, "width": 90},
    ]
    for fieldname, label in MONEY_COLUMNS:
        columns.append({"fieldname": fieldname, "label": label, "fieldtype": "Float", "precision": 2, "width": 130})
    columns.append({"fieldname": "end_date", "label": "Дата погашення", "fieldtype": "Date", "width": 110})
    return columns


def _period_sums(loan, date_from, date_to):
    """(received, repaid principal, interest accrued, interest paid) of posted documents inside the period."""
    received = flt(frappe.db.sql(
        """select coalesce(sum(document_amount), 0) from `tabBank Receipt`
        where docstatus = 1 and operation_kind = 'loan_received' and loan = %s
          and posting_date between %s and %s""",
        (loan, date_from, date_to))[0][0])
    paid, interest_paid = frappe.db.sql(
        """select coalesce(sum(document_amount), 0), coalesce(sum(interest_amount), 0)
        from `tabBank Payment`
        where docstatus = 1 and operation_kind = 'loan_repayment' and loan = %s
          and posting_date between %s and %s""",
        (loan, date_from, date_to))[0]
    accrued = flt(frappe.db.sql(
        """select coalesce(sum(r.amount_currency), 0)
        from `tabLoan Interest Accrual Row` r
        join `tabLoan Interest Accrual` a on a.name = r.parent
        where a.docstatus = 1 and r.loan = %s and a.posting_date between %s and %s""",
        (loan, date_from, date_to))[0][0])
    return received, flt(paid) - flt(interest_paid), accrued, flt(interest_paid)


def _loan_row(loan, date_from, date_to):
    received, repaid, accrued, interest_paid = _period_sums(loan.name, date_from, date_to)
    return {
        "label": loan.loan_title,
        "loan": loan.name,
        "currency": loan.currency,
        "annual_rate": flt(loan.annual_rate),
        "principal_opening": principal_balance(loan.name, add_days(date_from, -1)),
        "received": received,
        "repaid": repaid,
        "principal_closing": principal_balance(loan.name, date_to),
        "interest_accrued": accrued,
        "interest_paid": interest_paid,
        "interest_due": interest_balance(loan.name, date_to),
        "end_date": loan.end_date,
        "indent": 1,
    }


def _lender_names(names):
    if not names:
        return {}
    return {
        row.name: row.counterparty_name
        for row in frappe.get_all("Counterparty", filters={"name": ["in", list(names)]},
                                  fields=["name", "counterparty_name"])
    }


def get_data(filters):
    """Lender -> loan rows; group totals in UAH at the rate on date_to, loan rows in the loan currency."""
    date_from, date_to = getdate(filters.date_from), getdate(filters.date_to)
    conditions = {"organization": filters.organization, "deletion_mark": 0}
    for key in ("lender", "loan_kind"):
        if filters.get(key):
            conditions[key] = filters[key]
    if filters.get("loan"):
        conditions["name"] = filters.loan
    loans = frappe.get_all(
        "Loan", filters=conditions,
        fields=["name", "loan_title", "lender", "currency", "annual_rate", "start_date", "end_date"])
    lender_names = _lender_names({loan.lender for loan in loans})
    loans.sort(key=lambda loan: ((lender_names.get(loan.lender) or loan.lender or "").casefold(),
                                 loan.lender, loan.start_date or date_to, loan.name))

    groups, order = {}, []
    for loan in loans:
        row = _loan_row(loan, date_from, date_to)
        if filters.get("open_only") and not row["principal_closing"] and not row["interest_due"]:
            continue
        if loan.lender not in groups:
            groups[loan.lender] = []
            order.append(loan.lender)
        groups[loan.lender].append(row)

    data = []
    for lender in order:
        rows = groups[lender]
        group = {"label": lender_names.get(lender) or lender, "lender": lender, "indent": 0, "is_group": 1}
        for fieldname, _label in MONEY_COLUMNS:
            group[fieldname] = flt(sum(_to_uah(row[fieldname], row["currency"], date_to) for row in rows), 2)
        data.append(group)
        data.extend(rows)
    return data


def _to_uah(amount, currency, date):
    if not amount:
        return 0
    from hivefirm.company.currency_rates import to_accounting

    return to_accounting(amount, currency, date)


def execute(filters=None):
    """Validated filters -> (columns, rows)."""
    filters = validate_filters(filters)
    return get_columns(filters), get_data(filters)
