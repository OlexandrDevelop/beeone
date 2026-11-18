"""GRO-021 Payment Calendar Report structure.

Parameter dependencies (GRO-318), variants and drill-down (GRO-320) and
formatting (GRO-321) belong to the behavior tasks. This module holds the filter
contract, the defaults, the server checks and the calculation (GRO-319) of
docs/гроші/звіт-платіжний-календар.md. The report_engine.compose layer does not
exist in the code yet, so `execute` builds the columns and rows itself.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate, nowdate

ROLES = ("Бухгалтер-обліковець", "Керівник", "Менеджер з продажу")
PERIODICITY = ("day", "week", "month")
DIRECTIONS = ("receipt", "payment")
MAX_DAYS = 366
DEFAULT_DAYS = 30

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "currency", "label": "Currency", "fieldtype": "Link", "options": "Currency", "reqd": 1},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select", "options": "\n".join(PERIODICITY), "default": "day", "reqd": 1},
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty"},
    {"fieldname": "cash_flow_item", "label": "Cash Flow Item", "fieldtype": "Link", "options": "Cash Flow Item"},
    {"fieldname": "include_overdue", "label": "Include Overdue", "fieldtype": "Check", "default": "1"},
    {"fieldname": "direction", "label": "Direction", "fieldtype": "Select", "options": "\n" + "\n".join(DIRECTIONS)},
]


def get_filters():
    """Return an independent copy of the filter definitions."""
    return deepcopy(FILTERS)


def get_default_filters(today=None):
    """Defaults: today … today + 30 days, daily, accounting currency, overdue included, both directions."""
    from hivefirm.company.settings import get_setting

    today = getdate(today or nowdate())
    return {
        "period_from": str(today),
        "period_to": str(add_days(today, DEFAULT_DAYS)),
        "currency": get_setting("accounting_currency"),
        "periodicity": "day",
        "include_overdue": 1,
        "direction": "",
    }


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def validate_filters(filters):
    """Server checks of the parameters; the user's access is checked as well."""
    from hivefirm.company.settings import get_setting, is_enabled

    _check_access()
    filters = frappe._dict(filters or {})

    if not filters.period_from or not filters.period_to:
        frappe.throw(_("Вкажіть період звіту"))
    period_from, period_to = getdate(filters.period_from), getdate(filters.period_to)
    if period_from > period_to:
        frappe.throw(_("Дата початку періоду пізніша за дату кінця"))
    if date_diff(period_to, period_from) > MAX_DAYS:
        frappe.throw(_("Період не може перевищувати 366 днів"))

    currency = filters.currency or get_setting("accounting_currency")
    if currency != get_setting("accounting_currency") and not is_enabled("use_multi_currency"):
        frappe.throw(_("Валюта звіту відрізняється від валюти обліку, але облік у валютах вимкнено"))

    if (filters.periodicity or "day") not in PERIODICITY:
        frappe.throw(_("Періодичність має бути: день, тиждень або місяць"))
    if filters.direction and filters.direction not in DIRECTIONS:
        frappe.throw(_("Напрям має бути порожнім, «Надходження» або «Виплата»"))

    if filters.organization:
        if not frappe.db.exists("Organization", filters.organization) or not frappe.has_permission(
            "Organization", "read", doc=filters.organization
        ):
            frappe.throw(_("Організація недоступна"))
    return filters


FAR_DATE = "9999-12-31"
METRICS = ("opening", "receipt_plan", "payment_plan", "closing")
METRIC_LABELS = {
    "opening": "Початковий залишок",
    "receipt_plan": "Надходження",
    "payment_plan": "Виплати",
    "closing": "Кінцевий залишок",
}
DIRECTION_LABELS = {"receipt": "Надходження", "payment": "Виплата"}
OVERPAYMENT_LABEL = "Передоплата / понад план"
NO_ITEM = "Без статті"
NO_COUNTERPARTY = "Без контрагента"


def _periods(filters):
    """Columns: [{"fieldname", "from", "to"}]; the first and the last period are cut by the report limits."""
    from hivefirm.money.report.payment_calendar_report.payment_calendar_report_form import period_starts

    period_from, period_to = getdate(filters.period_from), getdate(filters.period_to)
    periodicity = filters.periodicity or "day"
    starts = period_starts(period_from, period_to, periodicity)
    periods = []
    for index, start in enumerate(starts):
        if index + 1 < len(starts):
            end = add_days(starts[index + 1], -1)
        else:
            end = period_to
        periods.append(
            {
                "fieldname": "p_" + start.strftime("%Y%m%d"),
                "from": max(start, period_from),
                "to": min(end, period_to),
            }
        )
    return periods


def _period_label(period, periodicity):
    if periodicity == "month":
        return period["from"].strftime("%m.%Y")
    if periodicity == "week":
        return f"{period['from'].strftime('%d.%m')}–{period['to'].strftime('%d.%m.%Y')}"
    return period["from"].strftime("%d.%m.%Y")


def get_columns(filters=None, periods=None):
    columns = [{"fieldname": "label", "label": _("Показник"), "fieldtype": "Data", "width": 300}]
    filters = frappe._dict(filters or {})
    for period in periods or []:
        columns.append(
            {
                "fieldname": period["fieldname"],
                "label": _period_label(period, filters.periodicity or "day"),
                "fieldtype": "Currency",
                "precision": 2,
                "width": 130,
            }
        )
    return columns


def _expand_item(item):
    from hivefirm.money.report.cash_flow_report.cash_flow_report import expand_item_group

    return set(expand_item_group(item))


def _allowed_organizations(filters):
    """The organization of the parameter; without it the organizations of the user's restrictions (None - all)."""
    if filters.organization:
        return {filters.organization}
    if frappe.session.user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(frappe.session.user) or {}).get("Organization")
    return {entry.get("doc") for entry in entries} if entries else None


def _plan_rows(filters, organizations):
    """The rest of the plan by (date, direction, item, counterparty, document) in the accounting currency."""
    from frappe.beeone.registers import query

    register_filters = {}
    if filters.organization:
        register_filters["organization"] = filters.organization
    if filters.direction:
        register_filters["direction"] = filters.direction
    if filters.counterparty:
        register_filters["counterparty"] = filters.counterparty
    items = _expand_item(filters.cash_flow_item) if filters.cash_flow_item else None
    rows = query.balance(
        "Payment Calendar",
        at=FAR_DATE,
        filters=register_filters,
        group_by=[
            "payment_date",
            "organization",
            "direction",
            "cash_flow_item",
            "counterparty",
            "planning_document_type",
            "planning_document",
        ],
        resources=["amount"],
    )
    result = []
    for row in rows:
        if organizations is not None and row.get("organization") not in organizations:
            continue
        if items is not None and row.get("cash_flow_item") not in items:
            continue
        amount = flt(row.get("amount"))
        if amount:
            result.append({**row, "payment_date": getdate(row["payment_date"]), "amount": amount})
    return result


def _opening_balance(filters, organizations):
    """The cash of the chosen organizations (all cash boxes and accounts) at the start of `period_from`."""
    from frappe.beeone.registers import query

    period_from, today = getdate(filters.period_from), getdate(nowdate())
    at = None if period_from >= today else add_days(period_from, -1)
    register_filters = {"organization": filters.organization} if filters.organization else {}
    rows = query.balance(
        "Cash Balance", at=at, filters=register_filters, group_by=["organization"], resources=["amount"]
    )
    return sum(
        flt(row.get("amount"))
        for row in rows
        if organizations is None or row.get("organization") in organizations
    )


def _converter(filters):
    """Accounting currency -> currency of the report at the rate on `period_from` (with multiplicity)."""
    from hivefirm.company.currency_rates import require_rate
    from hivefirm.company.settings import get_setting

    currency = filters.currency or get_setting("accounting_currency")
    if currency == get_setting("accounting_currency"):
        return lambda value: value
    found = require_rate(currency, filters.period_from)
    return lambda value: value * found["multiplicity"] / found["rate"]


def _label_of(doctype, name, field):
    if not name:
        return None
    return frappe.db.get_value(doctype, name, field) or name


def _bucket(row, periods, period_from, today, include_overdue):
    """(period index, overdue) of a plan row; None when it is out of the report."""
    date = row["payment_date"]
    if date < today and flt(row["amount"]) > 0:
        if not include_overdue:
            return None
        return 0, True
    for index, period in enumerate(periods):
        if period["from"] <= date <= period["to"]:
            return index, False
    return None


def execute(filters=None):
    filters = validate_filters(filters)
    filters.periodicity = filters.periodicity or "day"
    periods = _periods(filters)
    columns = get_columns(filters, periods)
    organizations = _allowed_organizations(filters)
    convert = _converter(filters)
    today, period_from = getdate(nowdate()), getdate(filters.period_from)
    include_overdue = cint(filters.include_overdue)
    size = len(periods)

    tree = {}  # direction -> item -> counterparty -> document -> row
    overpayments = {}
    totals = {"receipt": [0.0] * size, "payment": [0.0] * size}

    for row in _plan_rows(filters, organizations):
        amount = row["amount"]
        direction = row.get("direction")
        if amount < 0:
            # an overpayment: informational only, never moves `closing`
            for index, period in enumerate(periods):
                if period["from"] <= row["payment_date"] <= period["to"]:
                    key = (direction, row.get("cash_flow_item"), row.get("counterparty"), row.get("planning_document"))
                    entry = overpayments.setdefault(key, [0.0] * size)
                    entry[index] += -amount
                    break
            continue
        found = _bucket(row, periods, period_from, today, include_overdue)
        if not found:
            continue
        index, overdue = found
        node = (
            tree.setdefault(direction, {})
            .setdefault(row.get("cash_flow_item"), {})
            .setdefault(row.get("counterparty"), {})
            .setdefault(row.get("planning_document"), {"values": [0.0] * size, "overdue": 0})
        )
        node["values"][index] += amount
        node["overdue"] = node["overdue"] or int(overdue)
        totals.get(direction, [0.0] * size)[index] += amount

    def cells(values):
        return {period["fieldname"]: round(convert(value), 2) for period, value in zip(periods, values, strict=True)}

    def add(a, b):
        return [x + y for x, y in zip(a, b, strict=True)]

    rows = []
    for direction in DIRECTIONS:
        items = tree.get(direction)
        if not items:
            continue
        direction_rows = []
        direction_total = [0.0] * size
        for item in sorted(items, key=lambda x: x or ""):
            item_rows, item_total = [], [0.0] * size
            for counterparty in sorted(items[item], key=lambda x: x or ""):
                cp_rows, cp_total = [], [0.0] * size
                for document in sorted(items[item][counterparty], key=lambda x: x or ""):
                    node = items[item][counterparty][document]
                    cp_total = add(cp_total, node["values"])
                    cp_rows.append(
                        {
                            "label": document,
                            "indent": 3,
                            "row_type": "document",
                            "planning_document": document,
                            "overdue": node["overdue"],
                            **cells(node["values"]),
                        }
                    )
                item_total = add(item_total, cp_total)
                item_rows.append(
                    {
                        "label": _label_of("Counterparty", counterparty, "name") or _(NO_COUNTERPARTY),
                        "indent": 2,
                        "row_type": "counterparty",
                        "counterparty": counterparty,
                        **cells(cp_total),
                    }
                )
                item_rows.extend(cp_rows)
            direction_total = add(direction_total, item_total)
            direction_rows.append(
                {
                    "label": _label_of("Cash Flow Item", item, "title") or _(NO_ITEM),
                    "indent": 1,
                    "row_type": "item",
                    "cash_flow_item": item,
                    **cells(item_total),
                }
            )
            direction_rows.extend(item_rows)
        rows.append(
            {
                "label": _(DIRECTION_LABELS[direction]),
                "indent": 0,
                "row_type": "direction",
                "direction": direction,
                **cells(direction_total),
            }
        )
        rows.extend(direction_rows)

    for key in sorted(overpayments, key=lambda k: tuple(x or "" for x in k)):
        direction, item, counterparty, document = key
        rows.append(
            {
                "label": f"{_(OVERPAYMENT_LABEL)}: {document}",
                "indent": 0,
                "row_type": "overpayment",
                "direction": direction,
                "cash_flow_item": item,
                "counterparty": counterparty,
                "planning_document": document,
                **cells(overpayments[key]),
            }
        )

    opening, openings, closings = _opening_balance(filters, organizations), [], []
    for index in range(size):
        openings.append(opening)
        opening = opening + totals["receipt"][index] - totals["payment"][index]
        closings.append(opening)
    bottom = {
        "opening": openings,
        "receipt_plan": totals["receipt"],
        "payment_plan": totals["payment"],
        "closing": closings,
    }
    for metric in METRICS:
        rows.append(
            {
                "label": _(METRIC_LABELS[metric]),
                "indent": 0,
                "row_type": metric,
                "metric": metric,
                **cells(bottom[metric]),
            }
        )
    return columns, rows
