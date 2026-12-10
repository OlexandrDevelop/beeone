"""Automatic sources of the payment forecast (docs/гроші/звіт-платіжний-календар.md, «Автоматичні джерела прогнозу»).

Every source returns plan items in the accounting currency: {"payment_date", "organization", "direction", "cash_flow_item",
"counterparty", "planning_document_type", "planning_document", "amount", "source", "guard"}. They are calculated at every
report build and never written into the register «Платіжний календар»; `engine.apply_guard` takes off what a planning
document or a payment already covers.
"""

import calendar

import frappe
from frappe.utils import add_days, add_months, flt, get_first_day, get_last_day, getdate

SOURCES = ("salary", "taxes", "loans", "leases", "recurring")
SOURCE_LABELS = {
    "salary": "Зарплата (прогноз)",
    "taxes": "Податки й внески (прогноз)",
    "loans": "Кредити й позики (прогноз)",
    "leases": "Оренда й лізинг (прогноз)",
    "recurring": "Регулярні платежі (прогноз)",
}
PSEUDO_PREFIX = "auto:"
MIN_AMOUNT = 0.005


def pseudo_item(source):
    return PSEUDO_PREFIX + source


def _item(source, organization, date, amount, document_type, document, item=None, counterparty=None, direction="payment", guard=()):
    return {
        "source": source,
        "organization": organization,
        "payment_date": getdate(date),
        "direction": direction,
        "cash_flow_item": item or pseudo_item(source),
        "counterparty": counterparty,
        "planning_document_type": document_type,
        "planning_document": document,
        "amount": flt(amount, 2),
        "guard": tuple(guard),
    }


def _day(month_start, day):
    """The date of the month of `month_start` with the day cut to the length of the month."""
    month_start = getdate(month_start)
    return month_start.replace(day=min(int(day), calendar.monthrange(month_start.year, month_start.month)[1]))


def _accounting(amount, currency, on_date):
    """Amount of a loan in its currency -> the accounting currency at the rate of `on_date`."""
    from beeone_app.company.settings import get_setting

    if not currency or currency == get_setting("accounting_currency"):
        return flt(amount)
    from beeone_app.company.currency_rates import require_rate

    found = require_rate(currency, on_date)
    return flt(amount) * found["rate"] / found["multiplicity"]


# ---------------------------------------------------------------- salary


def salary(organization, today, date_to, settings):
    if not frappe.db.exists("DocType", "Payroll Statement"):
        return []
    item = settings.item_salary
    statements = frappe.get_all(
        "Payroll Statement",
        filters={"organization": organization, "statement_kind": "wages", "state": ("!=", "draft")},
        fields=["name", "state", "pay_period", "posting_date", "payout_deadline", "total_amount", "paid_amount", "payroll_advance"],
        limit_page_length=0,
    )
    items, salary_periods, advance_periods = [], set(), set()
    for row in statements:
        period = get_first_day(row.pay_period)
        (advance_periods if row.payroll_advance else salary_periods).add(period)
        rest = flt(row.total_amount) - flt(row.paid_amount)
        if row.state == "paid" or rest <= MIN_AMOUNT:
            continue
        date = getdate(row.payout_deadline or row.posting_date)
        if date <= getdate(date_to):
            items.append(_item("salary", organization, date, rest, "Payroll Statement", row.name, item))
    base = max(
        (r for r in statements if not r.payroll_advance and flt(r.total_amount) > 0),
        key=lambda r: (getdate(r.pay_period), r.name),
        default=None,
    )
    if base:
        # a wages statement of the month that has none yet: paid in the next month on the salary day
        month = get_first_day(add_months(today, -1))
        while month <= getdate(date_to):
            date = _day(add_months(month, 1), settings.salary_day)
            if month not in salary_periods and today <= date <= getdate(date_to):
                label = f"Зарплата за {month.strftime('%m.%Y')} (прогноз)"
                items.append(_item("salary", organization, date, base.total_amount, None, label, item))
            month = add_months(month, 1)
    if int(settings.advance_day or 0) and frappe.db.exists("DocType", "Payroll Advance"):
        last = frappe.get_all(
            "Payroll Advance",
            filters={"organization": organization, "docstatus": 1, "deletion_mark": 0},
            fields=["pay_period", "total_net"],
            order_by="pay_period desc",
            limit_page_length=0,
        )
        posted = {get_first_day(row.pay_period) for row in last}
        amount = next((flt(row.total_net) for row in last if flt(row.total_net) > 0), 0)
        month = get_first_day(today)
        while amount and month <= getdate(date_to):
            date = _day(month, settings.advance_day)
            if month not in posted and month not in advance_periods and today <= date <= getdate(date_to):
                label = f"Аванс за {month.strftime('%m.%Y')} (прогноз)"
                items.append(_item("salary", organization, date, amount, None, label, item))
            month = add_months(month, 1)
    return items


# ---------------------------------------------------------------- taxes


def taxes(organization, today, date_to, settings):
    """The logic of the payment assistant (T-455): the accrued unpaid debts by the deadlines of the payment."""
    from beeone_app.money import payment_assistant

    items = []
    for row in payment_assistant.tax_rows(organization, date_to):
        items.append(
            _item("taxes", organization, row["due"], float(row["debt"]), None, row["basis"], settings.item_taxes)
        )
    return items


# ---------------------------------------------------------------- loans


def _month_ends(start, end):
    day = get_last_day(start)
    while day <= end:
        yield day
        day = get_last_day(add_days(day, 1))


def loans(organization, today, date_to, settings):
    from beeone_app.money import loans as balances

    items = []
    for loan in frappe.get_all(
        "Loan",
        filters={"organization": organization, "deletion_mark": 0},
        fields=["name", "lender", "contract", "currency", "annual_rate", "end_date"],
        limit_page_length=0,
    ):
        principal = balances.principal_balance(loan.name, today)
        owed = balances.interest_balance(loan.name, today)
        if principal <= MIN_AMOUNT and owed <= MIN_AMOUNT:
            continue
        end = getdate(loan.end_date) if loan.end_date else None
        rate = flt(loan.annual_rate) / 36500

        def add(date, amount, loan=loan):
            amount = _accounting(amount, loan.currency, date)
            if amount > MIN_AMOUNT:
                items.append(
                    _item(
                        "loans", organization, date, amount, "Loan", loan.name, settings.item_loans,
                        counterparty=loan.lender, guard=("plan",),
                    )
                )

        if end and end < today:
            add(end, principal)
            add(end, owed)
            continue
        limit = min(getdate(date_to), end) if end else getdate(date_to)
        points = list(_month_ends(today, limit))
        if end and end <= getdate(date_to) and end not in points:
            points.append(end)
        cursor, carried = today, owed
        for point in sorted(points):
            carried += max(principal, 0) * rate * (point - cursor).days
            cursor = point
            add(point, carried)
            carried = 0
        if end and end <= getdate(date_to):
            add(end, principal)
    return items


# ---------------------------------------------------------------- leases


def leases(organization, today, date_to, settings):
    items = []
    for lease in frappe.get_all(
        "Lease Agreement",
        filters={"organization": organization, "deletion_mark": 0},
        fields=["name", "lease_kind", "counterparty", "start_date", "end_date", "monthly_rent", "vat_rate"],
        limit_page_length=0,
    ):
        first, last = max(getdate(lease.start_date), today), min(getdate(lease.end_date), getdate(date_to))

        def add(date, amount, lease=lease):
            if amount > MIN_AMOUNT:
                items.append(
                    _item(
                        "leases", organization, date, amount, "Lease Agreement", lease.name, settings.item_leases,
                        counterparty=lease.counterparty, guard=("plan", "paid"),
                    )
                )

        if lease.lease_kind == "finance":
            vat = flt(frappe.db.get_value("VAT Rate", lease.vat_rate, "rate")) if lease.vat_rate else 0
            for row in frappe.get_all(
                "Lease Schedule Row",
                filters={"parent": lease.name, "parenttype": "Lease Agreement"},
                fields=["payment_date", "amount"],
                limit_page_length=0,
            ):
                if first <= getdate(row.payment_date) <= last:
                    add(row.payment_date, flt(row.amount) * (1 + vat / 100))
            continue
        month = get_first_day(first)
        while month <= last:
            date = _day(month, settings.lease_payment_day)
            if first <= date <= last:
                add(date, flt(lease.monthly_rent))
            month = add_months(month, 1)
    return items


# ---------------------------------------------------------------- recurring payments


def recurring(organization, today, date_to, settings):
    from beeone_app.money.doctype.recurring_payment.recurring_payment import occurrences

    items = []
    for payment in frappe.get_all(
        "Recurring Payment",
        filters={"organization": organization, "is_active": 1, "deletion_mark": 0},
        fields=["name", "direction", "counterparty", "cash_flow_item", "amount", "periodicity", "start_date", "end_date"],
        limit_page_length=0,
    ):
        for date in occurrences(payment.periodicity, payment.start_date, payment.end_date, today, date_to):
            items.append(
                _item(
                    "recurring", organization, date, payment.amount, "Recurring Payment", payment.name, payment.cash_flow_item,
                    counterparty=payment.counterparty, direction=payment.direction, guard=("plan", "paid"),
                )
            )
    return items


COLLECTORS = {"salary": salary, "taxes": taxes, "loans": loans, "leases": leases, "recurring": recurring}
SWITCHES = {"salary": "use_salary", "taxes": "use_taxes", "loans": "use_loans", "leases": "use_leases", "recurring": "use_recurring"}


def collect(organizations, today, date_to, settings):
    """The items of the enabled sources for the organizations up to `date_to`."""
    items = []
    for organization in organizations:
        for source, collector in COLLECTORS.items():
            if int(settings.get(SWITCHES[source]) or 0):
                items.extend(collector(organization, getdate(today), getdate(date_to), settings))
    return items
