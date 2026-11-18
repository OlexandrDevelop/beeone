"""Period split of the Trial Balance (FIN-341): whole calendar months come from Management Totals,
the partial first and last months (edge days) from Management Entry."""

from datetime import timedelta

from frappe.utils import get_first_day, get_last_day, getdate

_ONE_DAY = timedelta(days=1)


def split(period_from, period_to):
    """Return (head_days, months, tail_days) of the days period_from…period_to (both included).

    head_days / tail_days: (first_day, last_day) of the incomplete edge month, or None.
    months: [(year, month), …] of the whole months in between.
    A period inside one month that is not whole is all edge: head_days, no months.
    """
    start, end = getdate(period_from), getdate(period_to)
    if end < start:
        return None, [], None

    first_whole = start if start == get_first_day(start) else get_first_day(start, 0, 1)
    last_whole_end = end if end == get_last_day(end) else get_first_day(end) - _ONE_DAY
    if last_whole_end < first_whole:
        # no whole month inside: the whole period is read from the entries
        return (start, end), [], None

    head = (start, first_whole - _ONE_DAY) if first_whole > start else None
    tail = (last_whole_end + _ONE_DAY, end) if last_whole_end < end else None
    months = []
    year, month = first_whole.year, first_whole.month
    while (year, month) <= (last_whole_end.year, last_whole_end.month):
        months.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return head, months, tail
