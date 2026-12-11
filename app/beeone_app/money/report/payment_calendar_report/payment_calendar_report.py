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

VARIANT_NAMES = ("Прогноз залишку", "За контрагентами", "Прострочені платежі", "Касові розриви")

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
    {"fieldname": "variant", "label": "Report Variant", "fieldtype": "Select", "options": "\n" + "\n".join(VARIANT_NAMES)},
    {"fieldname": "cash_box", "label": "Cash Box", "fieldtype": "Link", "options": "Cash Box"},
    {"fieldname": "bank_account", "label": "Bank Account", "fieldtype": "Link", "options": "Bank Account"},
    {"fieldname": "exclude_auto", "label": "Without Automatic Forecast", "fieldtype": "Check"},
    {"fieldname": "scenario", "label": "Scenario", "fieldtype": "Data", "hidden": 1},
]


def get_filters():
    """Return an independent copy of the filter definitions."""
    return deepcopy(FILTERS)


def get_default_filters(today=None):
    """Defaults: today … today + 30 days, daily, accounting currency, overdue included, both directions."""
    from beeone_app.company.settings import get_setting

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
    from beeone_app.company.settings import get_setting, is_enabled

    _check_access()
    from beeone_app.money.report.payment_calendar_report import variants

    filters = variants.apply(frappe._dict(filters or {}))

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
# T-2804: the order of the rows, as in 1C: the opening on top, the receipts and the payments (the groups of the tree),
# the closing and the lowest balance of the days of the period right after them
METRICS = ("opening", "receipt_plan", "payment_plan", "closing", "minimum")
METRIC_LABELS = {
    "opening": "Залишок на початок",
    "receipt_plan": "Надходження",
    "payment_plan": "Витрати",
    "closing": "Залишок на кінець",
    "minimum": "Мінімальний залишок у періоді",
}
# the rows of a balance (not a sum of plan rows): drawn as totals
BALANCE_METRICS = ("opening", "closing", "minimum")
DIRECTION_METRICS = {"receipt": "receipt_plan", "payment": "payment_plan"}
DIRECTION_LABELS = {"receipt": "Надходження", "payment": "Виплата"}
OVERPAYMENT_LABEL = "Передоплата / понад план"
NO_ITEM = "Без статті"
NO_COUNTERPARTY = "Без контрагента"


def _periods(filters):
    """Columns: [{"fieldname", "from", "to"}]; the first and the last period are cut by the report limits."""
    from beeone_app.money.report.payment_calendar_report.payment_calendar_report_form import period_starts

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


LABEL_WIDTH = 460


def get_columns(filters=None, periods=None):
    # T-2804: wide enough for a document in full («Замовлення покупця 00000000092 від 01.12.2026») at the deepest level
    columns = [{"fieldname": "label", "label": _("Показник"), "fieldtype": "Data", "width": LABEL_WIDTH}]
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
    from beeone_app.money.report.cash_flow_report.cash_flow_report import expand_item_group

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


def _register_rows(filters, organizations):
    """The rest of the register plan by (date, direction, item, counterparty, document) in the accounting currency."""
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


def _plan_rows(filters, organizations, with_scenario=True):
    """The plan by (date, direction, item, counterparty, document) in the accounting currency: the register rest plus the
    automatic forecast (T-2789: salary, taxes, loans, rent, recurring payments) without doubling, with the customer delays
    and the scenario «що як» of the user. Every row has `key`, `source` («register» or an automatic one)."""
    from beeone_app.money.cash_forecast import engine
    from beeone_app.money.cash_forecast.settings import get_settings

    scenario = filters.get("scenario") if with_scenario else None
    layered = frappe._dict(filters, scenario=scenario)
    items = engine.finalize(
        _register_rows(filters, organizations), organizations, nowdate(), filters.period_to or nowdate(), layered, get_settings()
    )
    wanted = _expand_item(filters.cash_flow_item) if filters.cash_flow_item else None
    result = []
    for row in items:
        if filters.direction and row.get("direction") != filters.direction:
            continue
        if filters.counterparty and row.get("counterparty") != filters.counterparty:
            continue
        if wanted is not None and row.get("cash_flow_item") not in wanted:
            continue
        result.append(row)
    return result


def _opening_balance(filters, organizations):
    """The cash of the chosen organizations (all cash boxes and accounts) at the start of `period_from`."""
    from frappe.beeone.registers import query

    period_from, today = getdate(filters.period_from), getdate(nowdate())
    at = None if period_from >= today else add_days(period_from, -1)
    register_filters = {"organization": filters.organization} if filters.organization else {}
    accounts = [a for a in (filters.cash_box, filters.bank_account) if a]
    total = 0.0
    for account in accounts or [None]:
        scope = {**register_filters, "cash_account": account} if account else register_filters
        rows = query.balance("Cash Balance", at=at, filters=scope, group_by=["organization"], resources=["amount"])
        total += sum(
            flt(row.get("amount")) for row in rows if organizations is None or row.get("organization") in organizations
        )
    return total


def _converter(filters):
    """Accounting currency -> currency of the report at the rate on `period_from` (with multiplicity)."""
    from beeone_app.company.currency_rates import require_rate
    from beeone_app.company.settings import get_setting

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


def _presentations(plan):
    """T-2801: {level: {key: label}} for the counterparties (their names, not codes) and the planning documents (their
    presentation «вид № від дата») of the plan rows; one query per DocType."""
    from frappe.beeone.presentation import document_titles

    counterparties = {row.get("counterparty") for row in plan if row.get("counterparty")}
    names = {}
    if counterparties:
        names = dict(
            frappe.get_all(
                "Counterparty",
                filters={"name": ["in", list(counterparties)]},
                fields=["name", "counterparty_name"],
                as_list=True,
            )
        )
    pairs = {(row.get("planning_document_type"), row.get("planning_document")) for row in plan if row.get("planning_document")}
    titles = document_titles(pairs)
    # a planning document without a number (Recurring Payment: hash name) is shown by its title
    for doctype in {d for d, _n in pairs if d and frappe.db.exists("DocType", d)}:
        meta = frappe.get_meta(doctype)
        if meta.has_field("number") or not meta.title_field or not meta.has_field(meta.title_field):
            continue
        wanted = [n for d, n in pairs if d == doctype]
        for name, title in frappe.get_all(doctype, filters={"name": ["in", wanted]}, fields=["name", meta.title_field], as_list=True):
            if title:
                titles[(doctype, name)] = f"{_(doctype)} «{title}»"
    documents = {name: titles.get((doctype, name), name) for doctype, name in pairs}
    return {"counterparty": {k: v or k for k, v in names.items()}, "planning_document": documents}


def _level_label(level, key, presentations=None):
    known = (presentations or {}).get(level) or {}
    if key in known:
        return known[key]
    if level == "direction":
        return _(DIRECTION_LABELS[key])
    if level == "cash_flow_item":
        from beeone_app.money.cash_forecast.sources import PSEUDO_PREFIX, SOURCE_LABELS

        if key and key.startswith(PSEUDO_PREFIX):
            return _(SOURCE_LABELS[key[len(PSEUDO_PREFIX) :]])
        return _label_of("Cash Flow Item", key, "title") or _(NO_ITEM)
    if level == "counterparty":
        return _label_of("Counterparty", key, "counterparty_name") or _(NO_COUNTERPARTY)
    return key


def _overdue_execute(filters, organizations, convert):
    """«Прострочені платежі»: documents with a positive overdue rest; no period columns."""
    today = getdate(nowdate())
    documents = {}
    plan = _plan_rows(filters, organizations)
    presentations = _presentations(plan)
    for row in plan:
        if row["payment_date"] >= today or row["amount"] <= 0:
            continue
        node = documents.setdefault(
            row.get("planning_document"),
            {"payment_date": row["payment_date"], "amount": 0.0, "direction": row.get("direction")},
        )
        node["payment_date"] = min(node["payment_date"], row["payment_date"])
        node["amount"] += row["amount"]
    columns = [
        {"fieldname": "label", "label": _("Документ планування"), "fieldtype": "Data", "width": 300},
        {"fieldname": "payment_date", "label": _("Дата платежу"), "fieldtype": "Date", "width": 110},
        {"fieldname": "overdue_days", "label": _("Прострочено, днів"), "fieldtype": "Int", "width": 120},
        {"fieldname": "amount", "label": _("Залишок"), "fieldtype": "Currency", "precision": 2, "width": 130},
    ]
    rows = []
    for document in sorted(documents, key=lambda d: (documents[d]["payment_date"], d or "")):
        node = documents[document]
        rows.append(
            {
                "label": _level_label("planning_document", document, presentations),
                "indent": 0,
                "row_type": "document",
                "planning_document": document,
                "direction": node["direction"],
                "overdue": 1,
                "payment_date": node["payment_date"],
                "overdue_days": date_diff(today, node["payment_date"]),
                "amount": round(convert(node["amount"]), 2),
                "overdue_amount": round(convert(node["amount"]), 2),
                "tones": {"label": ORANGE, "amount": ORANGE},
            }
        )
    return columns, rows


GAP_COLUMNS = (
    ("label", "Розрив", "Data", 200),
    ("date_from", "Початок", "Date", 110),
    ("date_to", "Кінець", "Date", 110),
    ("min_balance", "Мінімальний залишок", "Currency", 150),
    ("min_date", "Дата мінімуму", "Date", 110),
    ("shortfall", "Не вистачає", "Currency", 150),
)


def _gap_analysis(filters, plan, opening, convert):
    """The cash gaps by days (independent of the periodicity of the columns): see `cash_forecast.engine.analyze`."""
    from beeone_app.money.cash_forecast import engine

    days = _periods(frappe._dict(filters, periodicity="day"))
    today, period_from = getdate(nowdate()), getdate(filters.period_from)
    include_overdue = cint(filters.include_overdue)
    flows, receipts = {}, {}
    for row in plan:
        if row["amount"] <= 0:
            continue
        found = _bucket(row, days, period_from, today, include_overdue)
        if found:
            day = days[found[0]]["from"]
            amount = convert(row["amount"])
            flows[day] = flows.get(day, 0.0) + (amount if row.get("direction") == "receipt" else -amount)
            if row.get("direction") == "receipt":
                receipts[day] = receipts.get(day, 0.0) + amount
    return engine.analyze(convert(opening), flows, period_from, getdate(filters.period_to), receipts)


def _day(value):
    return getdate(value).strftime("%d.%m.%Y")


def gap_summary(analysis, currency=None):
    """The figures over the table (report_summary of the platform): the first gap, the deepest one, the shortfall, the
    recovery after the first gap (its date and the receipt that closes it). Without a gap one green card with the lowest
    balance of the period and its date (T-2804)."""
    first, deepest = analysis["first_gap"], analysis["deepest"]
    if not first:
        lowest = analysis.get("minimum")
        if not lowest:
            return [{"value": _("Розривів немає"), "label": _("Перший розрив"), "datatype": "Data", "indicator": "Green", "kind": "no_gap"}]
        return [{"value": lowest["balance"], "label": _("Розривів немає · мінімальний залишок на {0}").format(_day(lowest["date"])),
            "datatype": "Currency", "indicator": "Green", "currency": currency, "kind": "no_gap"}]
    if first.get("recovery_date"):
        # the receipt of the day that closes the gap; the date is in the label
        recovery = {"value": first["recovery_amount"], "label": _("Відновлення {0}: надходження").format(_day(first["recovery_date"])),
            "datatype": "Currency", "indicator": "Green", "currency": currency, "kind": "recovery"}
    else:
        recovery = {"value": _("Не відновлюється до {0}").format(_day(analysis["series"][-1][0])), "label": _("Відновлення"),
            "datatype": "Data", "indicator": "Red", "kind": "recovery"}
    return [
        {"value": _day(first["from"]), "label": _("Перший розрив"), "datatype": "Data", "indicator": "Red", "kind": "first_gap"},
        {"value": deepest["min_balance"], "label": _("Найглибший розрив"),
         "datatype": "Currency", "indicator": "Red", "currency": currency, "kind": "deepest"},
        {"value": analysis["shortfall"], "label": _("Не вистачає"), "datatype": "Currency", "indicator": "Red", "currency": currency,
         "kind": "shortfall"},
        recovery,
        {"value": len(analysis["gaps"]), "label": _("Розривів за період"), "datatype": "Int", "indicator": "Red", "kind": "gaps"},
    ]


def _gaps_execute(filters, plan, opening, convert):
    """«Касові розриви»: the list of all gaps of the period."""
    analysis = _gap_analysis(filters, plan, opening, convert)
    columns = [
        {"fieldname": name, "label": _(label), "fieldtype": fieldtype, "width": width, **({"precision": 2} if fieldtype == "Currency" else {})}
        for name, label, fieldtype, width in GAP_COLUMNS
    ]
    rows = []
    for gap in analysis["gaps"]:
        rows.append(
            {
                "label": f"{gap['from'].strftime('%d.%m.%Y')} – {gap['to'].strftime('%d.%m.%Y')}",
                "indent": 0,
                "row_type": "gap",
                "date_from": gap["from"],
                "date_to": gap["to"],
                "min_balance": gap["min_balance"],
                "min_date": gap["min_date"],
                "shortfall": gap["shortfall"],
                "tones": {"label": RED, "min_balance": RED, "shortfall": RED},
            }
        )
    return columns, rows, _account_message(filters), daily_chart(analysis, filters.currency), gap_summary(analysis, filters.currency)


def _account_message(filters):
    if filters.cash_box or filters.bank_account:
        return _("План не розділено за рахунками: відбір за касою/рахунком обмежує лише початковий залишок")
    return None


REPORT = "Payment Calendar Report"


def get_report_structure(filters=None):
    """The tab «Структура»: the levels of the variant (direction → item → counterparty → planning document by
    default); the columns are the periods, so there are no resources to put one under another. «Прострочені
    платежі» is a list of documents and keeps it."""
    from beeone_app.ledger.report import structure
    from beeone_app.money.report.payment_calendar_report import variants

    variant = variants.get_variant((filters or {}).get("variant"))
    return structure.declare(
        [
            (variants.DIRECTION, "Direction"),
            (variants.ITEM, "Cash Flow Item"),
            (variants.COUNTERPARTY, "Counterparty"),
            (variants.DOCUMENT, "Planning Document"),
        ],
        list(variant["levels"]),
    )


def execute(filters=None):
    from beeone_app.ledger.report import structure

    settings = structure.settings_of(REPORT)
    result = report_rows(filters, settings)
    columns, rows = structure.stack(result[0], result[1], get_report_structure(filters), settings)
    return (columns, rows, *result[2:])


def report_rows(filters=None, user_settings=None):
    """(columns, rows, message, chart) by the levels of the variant, or those the user chose in the tab «Структура»;
    (columns, rows) of «Прострочені платежі»."""
    from beeone_app.ledger.report import structure
    from beeone_app.money.report.payment_calendar_report import variants

    filters = validate_filters(filters)
    filters.periodicity = filters.periodicity or "day"
    organizations = _allowed_organizations(filters)
    convert = _converter(filters)
    settings = variants.get_variant(filters.get("variant"))
    if settings["overdue_only"]:
        return _overdue_execute(filters, organizations, convert)
    if settings.get("gaps_only"):
        return _gaps_execute(
            filters, _plan_rows(filters, organizations), _opening_balance(filters, organizations), convert
        )

    chosen = structure.chosen_levels(get_report_structure(filters), user_settings or structure.settings_of(REPORT))
    # T-2804: the receipts and the payments are always the outer groups (as in 1C), the chosen levels go under them
    levels = [level for level in (chosen or settings["levels"]) if level != variants.DIRECTION]
    periods = _periods(filters)
    columns = get_columns(filters, periods)
    today, period_from = getdate(nowdate()), getdate(filters.period_from)
    include_overdue = cint(filters.include_overdue)
    size = len(periods)

    def leaf():
        return {"values": [0.0] * size, "overdue": 0.0}

    # by direction, nested by `levels`; a leaf holds {"values", "overdue"} (the overdue part, it is in the first period)
    trees = {direction: (leaf() if not levels else {}) for direction in DIRECTIONS}
    overpayments = {}

    plan = _plan_rows(filters, organizations)
    for row in plan:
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
        if direction not in trees:
            continue
        found = _bucket(row, periods, period_from, today, include_overdue)
        if not found:
            continue
        index, overdue = found
        node = trees[direction]
        if levels:
            for level in levels[:-1]:
                node = node.setdefault(row.get(level), {})
            node = node.setdefault(row.get(levels[-1]), leaf())
        node["values"][index] += amount
        if overdue:
            node["overdue"] += amount

    def cells(values):
        return {period["fieldname"]: round(convert(value), 2) for period, value in zip(periods, values, strict=True)}

    def add(a, b):
        return [x + y for x, y in zip(a, b, strict=True)]

    def build(node, depth, path):
        """Rows of one level with their totals (values, overdue); the totals of a level are the sums of its children."""
        level = levels[depth]
        rows, total, late = [], [0.0] * size, 0.0
        order = sorted(node, key=lambda x: x or "")
        for key in order:
            child = node[key]
            keys = {**path, level: key}
            if depth == len(levels) - 1:
                values, overdue, children = child["values"], child["overdue"], []
            else:
                children, values, overdue = build(child, depth + 1, keys)
            total = add(total, values)
            late += overdue
            rows.append(
                {
                    "label": _level_label(level, key, presentations),
                    "indent": depth + 1,
                    "row_type": "document" if level == "planning_document" else level if level != "cash_flow_item" else "item",
                    **keys,
                    **_overdue_fields(overdue, convert),
                    **cells(values),
                }
            )
            rows.extend(children)
        return rows, total, late

    presentations = _presentations(plan)
    start = _opening_balance(filters, organizations)
    analysis = _gap_analysis(filters, plan, start, convert)

    groups, totals = [], {}
    for direction in DIRECTIONS:
        if levels:
            children, values, overdue = build(trees[direction], 0, {"direction": direction})
        else:
            children, values, overdue = [], trees[direction]["values"], trees[direction]["overdue"]
        metric = DIRECTION_METRICS[direction]
        totals[direction] = values
        groups.append(
            {
                "label": _(METRIC_LABELS[metric]),
                "indent": 0,
                "row_type": "direction",
                "metric": metric,
                "direction": direction,
                **_overdue_fields(overdue, convert),
                **cells(values),
            }
        )
        groups.extend(children)

    opening, openings, closings = start, [], []
    for index in range(size):
        openings.append(opening)
        opening = opening + totals["receipt"][index] - totals["payment"][index]
        closings.append(opening)

    def balance_row(metric, values):
        return {"label": _(METRIC_LABELS[metric]), "indent": 0, "row_type": metric, "metric": metric, "is_total_row": 1, **values}

    # the lowest balance of the days of a period (the gaps are by days: a gap inside a week or a month shows here)
    lowest = {}
    for period in periods:
        days = [balance for day, balance in analysis["series"] if period["from"] <= day <= period["to"]]
        lowest[period["fieldname"]] = round(min(days), 2) if days else None
    rows = [balance_row("opening", cells(openings)), *groups, balance_row("closing", cells(closings)), balance_row("minimum", lowest)]

    for key in sorted(overpayments, key=lambda k: tuple(x or "" for x in k)):
        direction, item, counterparty, document = key
        rows.append(
            {
                "label": f"{_(OVERPAYMENT_LABEL)}: {_level_label('planning_document', document, presentations)}",
                "indent": 0,
                "row_type": "overpayment",
                "direction": direction,
                "cash_flow_item": item,
                "counterparty": counterparty,
                "planning_document": document,
                **cells(overpayments[key]),
            }
        )
    for row in rows:
        row_tones = tones_of(row, periods)
        if row_tones:
            row["tones"] = row_tones
    summary = gap_summary(analysis, filters.currency)
    return columns, rows, _report_message(filters, rows), daily_chart(analysis, filters.currency), summary


def _overdue_fields(overdue, convert):
    """The overdue part of a row (in the first period): the row is orange, the tooltip of the cell shows the sum."""
    if not overdue:
        return {}
    return {"overdue": 1, "overdue_amount": round(convert(overdue), 2)}


def _report_message(filters, rows):
    """The line over the table: the account filter note and the legend of the orange colour (T-2804)."""
    lines = [line for line in (_account_message(filters),) if line]
    if any(row.get("overdue") for row in rows):
        lines.append(
            f'<span class="pcr-legend-overdue" style="color: {TONE_HEX[ORANGE]}">■</span> '
            + _("Помаранчевим — прострочені платежі й надходження: дата оплати минула, їх сума — у першому періоді")
        )
    if not lines:
        return None
    return lines if len(lines) > 1 else lines[0]


RED = "red"
ORANGE = "orange"
TONE_HEX = {RED: "#a50e0e", ORANGE: "#e65100"}


def tones_of(row, periods):
    """Conditional format of a row: {fieldname: tone}. A balance below zero (`closing`, `minimum`) is red; an overdue part
    is orange: the label and the first period, where the overdue plan is."""
    result = {}
    if row.get("row_type") in ("closing", "minimum"):
        for period in periods:
            if flt(row.get(period["fieldname"])) < 0:
                result[period["fieldname"]] = RED
    elif row.get("overdue"):
        result["label"] = ORANGE
        if periods:
            result[periods[0]["fieldname"]] = ORANGE
    return result


def daily_chart(analysis, currency=None):
    """T-2804: the balance by days whatever the periodicity of the columns (a gap inside a week shows), compact: drawn by
    payment_calendar_report.js (`pcr_chart`) with the zero line, the part below zero red and the marks of the first and
    the deepest gap. `data` stays a line chart of the platform for the other consumers (dashboard, export)."""
    series = analysis["series"]
    if not series:
        return None
    first, deepest = analysis["first_gap"], analysis["deepest"]

    def mark(gap, day_key, kind):
        return {"kind": kind, "date": str(gap[day_key]), "balance": dict(series).get(gap[day_key])}

    return {
        "type": "line",
        "height": CHART_HEIGHT,
        "data": {
            "labels": [day.strftime("%d.%m.%Y") for day, _balance in series],
            "datasets": [{"name": _("Залишок на кінець дня"), "values": [balance for _day, balance in series]}],
        },
        "pcr_chart": {
            "dates": [str(day) for day, _balance in series],
            "balances": [balance for _day, balance in series],
            "currency": currency,
            "marks": [mark(first, "from", "first"), mark(deepest, "min_date", "deepest")] if first else [],
            "labels": {
                "first": _("Перший розрив"),
                "deepest": _("Найглибший розрив"),
                "title": _("Залишок на кінець дня"),
                "thousand": _("тис."),
                "million": _("млн"),
                "overdue": _("Прострочено"),
            },
        },
    }


CHART_HEIGHT = 160


def table_model(filters):
    """Table model of the platform (`frappe.beeone.report_export`): the report as the screen shows it."""
    filters = validate_filters(filters)
    columns, rows = report_rows(filters)[:2]
    model_rows = []
    for row in rows:
        row_tones = row.get("tones") or {}
        kind = "total" if row.get("row_type") in BALANCE_METRICS else ("group" if not row.get("indent") else "item")
        model_rows.append(
            {
                "kind": kind,
                "level": row.get("indent") or 0,
                "cells": dict(row),
                "format": {
                    name: {"color": TONE_HEX[tone]} for name, tone in row_tones.items()
                },
            }
        )
    return {
        "title": _("Платіжний календар"),
        "lines": [
            f"{_('Період')}: {getdate(filters.period_from).strftime('%d.%m.%Y')} – {getdate(filters.period_to).strftime('%d.%m.%Y')}",
            f"{_('Валюта')}: {filters.currency}",
        ],
        "columns": [
            {"key": c["fieldname"], "label": c["label"], "kind": "text" if c["fieldname"] in ("label", "planning_document") else (
                "date" if c.get("fieldtype") == "Date" else "money")}
            for c in columns
        ],
        "rows": model_rows,
        "message": None,
    }


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the report as the screen shows it, through the platform `report_export`."""
    import json

    from frappe.beeone import report_export as export

    if isinstance(filters, str):
        filters = json.loads(filters)
    table = table_model(filters)
    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"payment_calendar.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


CHECK_TOLERANCE = 0.01


def _check(name, ok, expected, actual, period=None):
    return {"check": name, "ok": bool(ok), "expected": expected, "actual": actual, "period": period}


@frappe.whitelist()
def verify(filters=None, report=None):
    """Control ratios of docs/гроші/звіт-платіжний-календар.md, "Перевірка правильності".

    1. `closing(n) = opening(n+1)` for neighbour periods;
    2. Σ(receipt_plan − payment_plan) of a period (without overdue) = the rest of the `Payment Calendar` register
       by `payment_date` in the period;
    3. `opening` of the first period = `closing` of «Залишки грошових коштів» (GRO-311) before `period_from`,
       in the report currency.

    `report` (optional, (columns, rows)) is the report to check instead of a fresh one; it lets a tampered
    result be detected. Returns {"ok": bool, "checks": [...]}."""
    import json

    if isinstance(filters, str):
        filters = json.loads(filters)
    if isinstance(report, str):
        report = json.loads(report)
    filters = validate_filters(filters)
    filters.periodicity = filters.periodicity or "day"
    if filters.get("variant") in ("Прострочені платежі", "Касові розриви"):
        frappe.throw(_("Перевірка неможлива для варіанта без колонок періодів"))
    organizations = _allowed_organizations(filters)
    convert = _converter(filters)
    periods = _periods(filters)
    today = getdate(nowdate())

    if report:
        rows = report[1]
    else:
        # the plan rows are checked without overdue ones; the chain and the opening on the full report
        rows = report_rows(filters)[1]
    by_metric = {row["metric"]: row for row in rows if row.get("metric")}
    checks = []

    for left, right in zip(periods, periods[1:]):
        closing = flt(by_metric["closing"].get(left["fieldname"]))
        opening = flt(by_metric["opening"].get(right["fieldname"]))
        checks.append(_check("closing_equals_next_opening", abs(closing - opening) <= CHECK_TOLERANCE, closing, opening, right["fieldname"]))

    layered = _plan_rows(filters, organizations)
    # the register is compared with the register rows of the layer; the automatic forecast is taken off the report
    plan_rows = [row for row in layered if row.get("source") == "register"]
    auto_rows = [row for row in layered if row.get("source") != "register" and row["amount"] > 0]
    include_overdue = cint(filters.include_overdue)
    for period in periods:
        register = 0.0
        for row in plan_rows:
            if not (period["from"] <= row["payment_date"] <= period["to"]) or row["amount"] < 0:
                continue
            if row["payment_date"] < today:
                continue  # overdue
            register += row["amount"] if row.get("direction") == "receipt" else -row["amount"]
        register = round(convert(register), 2)
        report_sum = flt(by_metric["receipt_plan"].get(period["fieldname"])) - flt(by_metric["payment_plan"].get(period["fieldname"]))
        automatic = 0.0
        for row in auto_rows:
            found = _bucket(row, periods, getdate(filters.period_from), today, include_overdue)
            if found and periods[found[0]] is period:
                automatic += row["amount"] if row.get("direction") == "receipt" else -row["amount"]
        report_sum = report_sum - round(convert(automatic), 2)
        overdue = 0.0
        if period is periods[0] and cint(filters.include_overdue):
            for row in plan_rows:
                if row["payment_date"] < today and row["amount"] > 0:
                    overdue += row["amount"] if row.get("direction") == "receipt" else -row["amount"]
        report_sum = round(report_sum - round(convert(overdue), 2), 2)
        checks.append(_check("plan_equals_register", abs(report_sum - register) <= CHECK_TOLERANCE, register, report_sum, period["fieldname"]))

    if periods and not (filters.cash_box or filters.bank_account):
        # the «Залишки грошових коштів» (GRO-311) opening: Cash Balance rows before the start of `period_from`,
        # the plain sum of the signed amounts, in the accounting currency (the same rule as its `_collect`)
        conditions = [["posting_date", "<", filters.period_from]]
        if filters.organization:
            conditions.append(["organization", "=", filters.organization])
        cash_opening = 0.0
        for row in frappe.get_list(
            "Cash Balance",
            filters=conditions,
            fields=["organization", {"SUM": "amount", "as": "total"}],
            group_by="organization",
            limit_page_length=0,
        ):
            if organizations is not None and row.get("organization") not in organizations:
                continue
            cash_opening += flt(row.get("total"))
        expected = round(convert(cash_opening), 2)
        actual = flt(by_metric["opening"].get(periods[0]["fieldname"]))
        checks.append(_check("opening_equals_cash_balance", abs(expected - actual) <= CHECK_TOLERANCE, expected, actual, periods[0]["fieldname"]))

    return {"ok": all(c["ok"] for c in checks), "checks": checks}


def _resolve_period(periods, column):
    """Period of a column: by its fieldname («p_YYYYMMDD») or by a date inside it."""
    for period in periods:
        if column == period["fieldname"]:
            return period
    try:
        date = getdate(column)
    except Exception:
        frappe.throw(_("Невідома колонка: {0}").format(column))
    for period in periods:
        if period["from"] <= date <= period["to"]:
            return period
    frappe.throw(_("Колонка поза періодом звіту: {0}").format(column))


@frappe.whitelist()
def drilldown(row_key, column=None, filters=None):
    """Amount -> planning documents (customer order, supplier order, invoice, expense request) with the
    rest of the plan in the column; a document is opened by ``{"doctype", "name"}``.

    `row_key`: the keys of the report row (`direction`, `cash_flow_item`, `counterparty`,
    `planning_document`) or `metric` (`receipt_plan` / `payment_plan`); a metric name alone is accepted.
    Without `column` (or on a row of the «Прострочені платежі» variant) the whole row is taken."""
    import json

    if isinstance(row_key, str):
        try:
            row_key = json.loads(row_key)
        except ValueError:
            row_key = {"metric": row_key}
    if isinstance(filters, str):
        filters = json.loads(filters)
    row_key = frappe._dict(row_key or {})
    filters = validate_filters(filters)
    filters.periodicity = filters.periodicity or "day"

    metric = row_key.get("metric") or row_key.get("row_type")
    if metric in BALANCE_METRICS:
        return []
    direction = row_key.get("direction")
    if metric in ("receipt_plan", "payment_plan"):
        direction = metric.split("_")[0]
    overdue_only = (filters.get("variant") == "Прострочені платежі")

    organizations = _allowed_organizations(filters)
    convert = _converter(filters)
    periods = _periods(filters)
    period = _resolve_period(periods, column) if column and not overdue_only else None
    today, period_from = getdate(nowdate()), getdate(filters.period_from)
    include_overdue = cint(filters.include_overdue)
    overpayment = row_key.get("row_type") == "overpayment"

    documents = {}
    for row in _plan_rows(filters, organizations):
        if direction and row.get("direction") != direction:
            continue
        if any(
            row_key.get(field) is not None and (row.get(field) or None) != (row_key.get(field) or None)
            for field in ("cash_flow_item", "counterparty", "planning_document")
        ):
            continue
        if overdue_only:
            if row["payment_date"] >= today or row["amount"] <= 0:
                continue
        elif overpayment:
            if row["amount"] >= 0 or not (period and period["from"] <= row["payment_date"] <= period["to"]):
                continue
        else:
            if row["amount"] < 0:
                continue
            found = _bucket(row, periods, period_from, today, include_overdue)
            if not found or (period and periods[found[0]] is not period):
                continue
        key = (row.get("planning_document_type"), row.get("planning_document"))
        node = documents.setdefault(key, {"payment_date": row["payment_date"], "remainder": 0.0})
        node["payment_date"] = min(node["payment_date"], row["payment_date"])
        node["remainder"] += abs(row["amount"]) if overpayment else row["amount"]

    result = []
    for (doctype, name), node in sorted(documents.items(), key=lambda i: (i[1]["payment_date"], i[0][1] or "")):
        result.append(
            {
                "doctype": doctype,
                "name": name,
                "document": name,
                "payment_date": node["payment_date"],
                "remainder": round(convert(node["remainder"]), 2),
            }
        )
    return result


MAX_SCENARIO_ROWS = 500


def _scenario_filters(filters):
    import json

    if isinstance(filters, str):
        filters = json.loads(filters)
    filters = validate_filters(filters)
    filters.periodicity = filters.periodicity or "day"
    return filters


@frappe.whitelist()
def plan_items(filters=None):
    """The plan rows for the scenario «що як»: every row with its `key`, the date and the amount, and what the current
    scenario does with it (`moved_to`, `excluded`). The rows are taken without the scenario."""
    from beeone_app.money.cash_forecast import engine
    from beeone_app.money.cash_forecast.sources import SOURCE_LABELS

    filters = _scenario_filters(filters)
    organizations = _allowed_organizations(filters)
    convert = _converter(filters)
    scenario = engine.parse_scenario(filters.get("scenario"))
    today, period_to = getdate(nowdate()), getdate(filters.period_to)
    rows = []
    for row in _plan_rows(filters, organizations, with_scenario=False):
        if row["amount"] <= 0 or row["payment_date"] > period_to:
            continue
        if row["payment_date"] < today and not cint(filters.include_overdue):
            continue
        rows.append(
            {
                "key": row["key"],
                "source": row["source"],
                "direction": row.get("direction"),
                "payment_date": row.get("original_date") or row["payment_date"],
                "amount": round(convert(row["amount"]), 2),
                "counterparty": row.get("counterparty"),
                "doctype": row.get("planning_document_type"),
                "document": row.get("planning_document"),
                "overdue": int(row["payment_date"] < today),
                "moved_to": scenario["move"].get(row["key"]),
                "excluded": int(row["key"] in scenario["exclude"]),
            }
        )
    rows.sort(key=lambda r: (str(r["payment_date"]), -r["amount"]))
    for row in rows:
        row["source_label"] = _(SOURCE_LABELS[row["source"]]) if row["source"] in SOURCE_LABELS else _("План")
    return rows[:MAX_SCENARIO_ROWS]


@frappe.whitelist()
def create_request(key, payment_date=None, filters=None):
    """The scenario made real: a row with a planning document opens it (the date is changed there); an automatic
    payment row gives the values of a new «Заявка на витрачання коштів» dated `payment_date` (the initiator, the contract and
    the form of payment are chosen by the user in the form). Needs the right to create it."""
    filters = _scenario_filters(filters)
    organizations = _allowed_organizations(filters)
    row = next((r for r in _plan_rows(filters, organizations, with_scenario=False) if r["key"] == key), None)
    if not row:
        frappe.throw(_("Рядок плану не знайдено"))
    if row["source"] == "register":
        if not frappe.has_permission(row["planning_document_type"], "write", doc=row["planning_document"]):
            frappe.throw(_("Недостатньо прав"), frappe.PermissionError)
        return {"doctype": row["planning_document_type"], "name": row["planning_document"], "created": 0}
    if row.get("direction") != "payment":
        frappe.throw(_("Заявку на витрачання коштів створюють лише для виплат"))
    if not frappe.has_permission("Payment Request", "create"):
        frappe.throw(_("Недостатньо прав"), frappe.PermissionError)
    from beeone_app.money.cash_forecast.sources import PSEUDO_PREFIX

    item = row.get("cash_flow_item")
    values = {
        "organization": row["organization"],
        "counterparty": row.get("counterparty"),
        "cash_flow_item": None if not item or item.startswith(PSEUDO_PREFIX) else item,
        "document_amount": row["amount"],
        "payment_date": str(getdate(payment_date or row["payment_date"])),
    }
    return {"doctype": "Payment Request", "name": None, "created": 0, "values": {k: v for k, v in values.items() if v}}
