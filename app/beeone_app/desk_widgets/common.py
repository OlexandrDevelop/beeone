"""Shared parts of the desktop widgets of the manager (T-2762): the options, the periods, the titles of links.

Every query of a widget goes through `frappe.get_list` or the register query (the permissions and the row
restrictions of the user); a widget without data returns `{"empty": 1}` and shows the empty state, never made-up
figures.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, get_first_day, getdate, nowdate

NOT_SET = "Not set"
OTHERS = "Others"
MAX_PARTS = 5  # a donut / a list shows the largest parts, the rest is «Others»


def business_lines() -> list:
    """The choices of the option «Business line»: the lines the user may read (not marked for deletion)."""
    rows = frappe.get_list(
        "Business Line", filters={"deletion_mark": 0}, fields=["name", "title"], order_by="title asc", limit_page_length=200
    )
    return [[r.name, r.title or r.name] for r in rows]


def organizations() -> list:
    """The choices of the option «Organization»: the organizations the user may read."""
    rows = frappe.get_list("Organization", fields=["name", "title"], order_by="title asc", limit_page_length=200)
    return [[r.name, r.title or r.name] for r in rows]


def option_period(default="month", choices=None):
    return {
        "name": "period",
        "label": _("Period"),
        "choices": choices or [["month", _("Month")], ["day", _("Day")]],
        "default": default,
    }


OPTION_BUSINESS_LINE = {
    "name": "business_line",
    "label": "Business line",
    "choices": "beeone_app.desk_widgets.common.business_lines",
    "empty": "All business lines",
}
OPTION_ORGANIZATION = {
    "name": "organization",
    "label": "Organization",
    "choices": "beeone_app.desk_widgets.common.organizations",
    "empty": "All organizations",
}


def translated(option: dict) -> dict:
    return {**option, "label": _(option["label"]), **({"empty": _(option["empty"])} if "empty" in option else {})}


def today():
    return getdate(nowdate())


def period_range(period: str, day=None):
    """(start, end) of «День» (today) and «Місяць» (the first day of the month … today, as the report «Валовий
    прибуток» opens), the quarter and the year (the whole of them: a budget plans whole periods)."""
    day = getdate(day or nowdate())
    if period == "day":
        return day, day
    if period == "quarter":
        start = day.replace(month=3 * ((day.month - 1) // 3) + 1, day=1)
        return start, add_days(add_months(start, 3), -1)
    if period == "year":
        return day.replace(month=1, day=1), day.replace(month=12, day=31)
    return get_first_day(day), day


def titles(doctype: str, names, field="title") -> dict:
    """{name: title} of the links (the name when the document has no such field)."""
    names = [n for n in set(names) if n]
    if not names:
        return {}
    meta = frappe.get_meta(doctype)
    if not meta.has_field(field):
        field = meta.title_field if meta.title_field and meta.has_field(meta.title_field) else None
    if not field:
        return {n: n for n in names}
    return {r[0]: r[1] or r[0] for r in frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field], as_list=True)}


def top_parts(parts: list, limit=MAX_PARTS) -> list:
    """The largest parts [{key, label, value, …}] (by value), the rest summed into «Others»."""
    parts = sorted(parts, key=lambda p: -abs(p["value"]))
    if len(parts) <= limit:
        return parts
    shown, rest = parts[: limit - 1], parts[limit - 1 :]
    other = {"key": "__other__", "label": _(OTHERS), "value": sum(p["value"] for p in rest), "other": 1}
    for field in rest[0]:
        if field not in other and isinstance(rest[0][field], int | float):
            other[field] = sum(p.get(field) or 0 for p in rest)
    return [*shown, other]


def currency() -> str:
    """The accounting currency: the registers keep the amounts in it."""
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency") or ""


def percent(part, whole):
    return round(part / whole * 100, 1) if whole else None


def report_link(report: str, filters: dict) -> dict:
    """What a click on the widget opens: the report with these filters (empty filters are left out)."""
    return {"report": report, "filters": {k: str(v) for k, v in filters.items() if v not in (None, "")}}
