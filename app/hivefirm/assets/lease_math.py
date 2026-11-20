# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Finance lease calculation (algorithm A1 of docs/майно/договори-оренди.md, НП(С)БО 14 п. 6–7).

Pure functions without database access: the controller and the form of Lease Agreement call them.
"""

from datetime import date, datetime

BISECTION_STEPS = 100
RATE_CAP = 100000.0
RATE_PRECISION = 6


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def year_fraction(d1, d2):
    """Share of a year between two dates: full months / 12 when the day matches, else days / 365."""
    d1, d2 = _date(d1), _date(d2)
    if d2 <= d1:
        return 0.0
    if d1.day == d2.day:
        return ((d2.year - d1.year) * 12 + d2.month - d1.month) / 12
    return (d2 - d1).days / 365


def _present_value(start_date, payments, rate):
    factor = 1 + rate / 100
    return sum(amount / factor ** year_fraction(start_date, when) for when, amount in payments)


def present_value(start_date, payments, discount_rate):
    return round(_present_value(start_date, payments, discount_rate), 2)


def recognised_value(fair_value, pv):
    fair_value = fair_value or 0
    return min(fair_value, pv) if fair_value > 0 else pv


def effective_rate(start_date, payments, discount_rate, recognised, pv):
    """The discount rate when the recognised value is the present value, else the rate r >= discount_rate
    at which the present value of the payments equals the recognised value (bisection)."""
    if recognised >= pv or not payments:
        return discount_rate
    low, high = float(discount_rate), float(discount_rate) + 1.0
    while _present_value(start_date, payments, high) > recognised and high < RATE_CAP:
        high *= 2
    for _ in range(BISECTION_STEPS):
        mid = (low + high) / 2
        if _present_value(start_date, payments, mid) > recognised:
            low = mid
        else:
            high = mid
    return round((low + high) / 2, RATE_PRECISION)


def schedule_rows(start_date, payments, balance, rate):
    """Interest, principal and balance of every row; payments are (date, amount) sorted by date."""
    rows = []
    previous = _date(start_date)
    last = len(payments) - 1
    for index, (when, amount) in enumerate(payments):
        when = _date(when)
        if index == last:
            interest = max(round(amount - balance, 2), 0)
        else:
            interest = round(balance * ((1 + rate / 100) ** year_fraction(previous, when) - 1), 2)
        principal = round(amount - interest, 2)
        balance = round(balance + interest - amount, 2)
        rows.append({"interest": interest, "principal": principal, "balance": balance})
        previous = when
    return rows


def calculate(start_date, payments, discount_rate, fair_value):
    """Whole algorithm A1: the totals and the rows (in the order of `payments`, which must be sorted by date)."""
    discount_rate = discount_rate or 0
    pv = present_value(start_date, payments, discount_rate)
    recognised = recognised_value(fair_value, pv)
    rate = effective_rate(start_date, payments, discount_rate, recognised, pv)
    return {
        "present_value": pv,
        "recognised_value": recognised,
        "effective_rate": rate,
        "rows": schedule_rows(start_date, payments, recognised, rate),
    }
