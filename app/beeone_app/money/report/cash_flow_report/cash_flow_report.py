"""GRO-020 report structure: Cash Flow Report (direct method).

GRO-315 calculates the rows: activity -> item (with groups) -> counterparty over
the turnovers of the `Cash Balance` register in the accounting currency. Parameter
dependencies are GRO-314, variants and drill-down GRO-316.
"""

from copy import deepcopy
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import flt, formatdate, get_first_day, get_last_day, getdate, nowdate

REF_DOCTYPE = "Cash Balance"
ROLES = ("Бухгалтер-обліковець", "Керівник")
ACTIVITIES = ("operating", "investing", "financing")
CASH_KINDS = ("cash", "bank")
CASH_ACCOUNT_DOCTYPES = {"cash": "Cash Box", "bank": "Bank Account"}

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "cash_kind", "label": "Cash Kind", "fieldtype": "Select", "options": "\n" + "\n".join(CASH_KINDS)},
    {"fieldname": "cash_account", "label": "Cash Account", "fieldtype": "Dynamic Link", "options": "cash_kind"},
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty"},
    {"fieldname": "cash_flow_item", "label": "Cash Flow Item", "fieldtype": "Link", "options": "Cash Flow Item"},
    {"fieldname": "cash_flow_activity", "label": "Cash Flow Activity", "fieldtype": "Select", "options": "\n" + "\n".join(ACTIVITIES)},
    {"fieldname": "include_transfers", "label": "Include Transfers", "fieldtype": "Check", "default": "0"},
]

COLUMNS = [
    {"fieldname": "receipt", "label": "Receipt", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "payment", "label": "Payment", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "net", "label": "Net Flow", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "opening", "label": "Opening Balance", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "closing", "label": "Closing Balance", "fieldtype": "Currency", "precision": 2, "width": 140},
]


def get_filters():
    """Return an independent copy of the filter definitions."""
    return deepcopy(FILTERS)


def get_columns(filters=None):
    """Return an independent copy of the column definitions."""
    return deepcopy(COLUMNS)


def get_default_filters(today=None):
    """Defaults: the current month, transfers excluded."""
    today = getdate(today or nowdate())
    return {
        "period_from": str(get_first_day(today)),
        "period_to": str(get_last_day(today)),
        "include_transfers": 0,
    }


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def expand_item_group(item):
    """A group of cash flow items stands for all its descendant items."""
    if not item:
        return []
    if not frappe.db.get_value("Cash Flow Item", item, "is_group"):
        return [item]
    result, queue = [], [item]
    while queue:
        children = frappe.get_all(
            "Cash Flow Item", filters={"parent_item": ["in", queue]}, fields=["name", "is_group"]
        )
        queue = [c.name for c in children if c.is_group]
        result.extend(c.name for c in children if not c.is_group)
    return result


def validate_filters(filters):
    """Server checks of the parameters (GRO-020)."""
    if not filters.get("period_from") or not filters.get("period_to"):
        frappe.throw(_("Вкажіть період звіту"))

    if getdate(filters.period_from) > getdate(filters.period_to):
        frappe.throw(_("Дата початку періоду пізніша за дату кінця"))

    organization = filters.get("organization")
    if organization and not frappe.has_permission("Organization", "read", doc=organization):
        frappe.throw(_("Організація недоступна"))

    activity = filters.get("cash_flow_activity")
    if activity and activity not in ACTIVITIES:
        frappe.throw(_("Невірний вид діяльності"))

    cash_kind = filters.get("cash_kind")
    if cash_kind and cash_kind not in CASH_KINDS:
        frappe.throw(_("Невірний тип грошових коштів"))

    filters.cash_flow_items = expand_item_group(filters.get("cash_flow_item"))


MONTHS_UK = (
    "Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень",
    "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень",
)
ACTIVITY_LABELS = {
    "operating": "Операційна діяльність",
    "investing": "Інвестиційна діяльність",
    "financing": "Фінансова діяльність",
}
NO_ITEM = "Без статті"
NO_COUNTERPARTY = "Без контрагента"
NO_ACTIVITY = "Без виду діяльності"
NO_ORGANIZATION = "Без організації"
BY_MONTHS = ("by_months", "За місяцями")
LABEL_COLUMN = {"fieldname": "label", "label": "Item", "fieldtype": "Data", "width": 320}
NOTE_OPENING = "у т.ч. початкові залишки"
MONEY_FIELDS = ("receipt", "payment", "net")
KEY_FIELDS = ("organization", "cash_account", "cash_flow_activity", "cash_flow_item", "counterparty")


def _flag(filters, key, default):
    value = filters.get(key)
    return default if value is None else bool(int(value))


def _is_by_months(filters):
    return filters.get("variant") in BY_MONTHS or bool(int(filters.get("by_months") or 0))


def _months(filters):
    start, end = getdate(filters.period_from), getdate(filters.period_to)
    result, current = [], start.replace(day=1)
    while current <= end:
        result.append((current.year, current.month))
        current = (current.replace(day=28) + timedelta(days=4)).replace(day=1)
    return result


def _month_key(year, month):
    return f"m_{year}_{month:02d}"


def _month_columns(filters):
    return [
        {
            "fieldname": _month_key(y, m),
            "label": f"{MONTHS_UK[m - 1]} {y}",
            "fieldtype": "Currency",
            "precision": 2,
            "width": 140,
        }
        for y, m in _months(filters)
    ]


def _signed(row):
    """Amount of a register row: positive for a receipt, negative for an expense (as stored)."""
    return flt(row.amount)


def _dimension_filters(filters):
    result = {}
    for key in ("organization", "cash_kind", "cash_account"):
        if filters.get(key):
            result[key] = filters[key]
    return result


def _item_info(name, cache):
    if name not in cache:
        cache[name] = frappe.db.get_value(
            "Cash Flow Item", name, ["title", "parent_item", "cash_flow_activity", "predefined_id"], as_dict=True
        ) or frappe._dict(title=name, parent_item=None, cash_flow_activity=None, predefined_id=None)
    return cache[name]


def _item_chain(name, cache):
    """Names from the root group down to the item."""
    chain, seen = [], set()
    while name and name not in seen:
        seen.add(name)
        chain.append(name)
        name = _item_info(name, cache).parent_item
    return chain[::-1]


def _opening(filters):
    """Register balance of `amount` at the start of the period (cash dimensions only)."""
    reg_filters = {**_dimension_filters(filters), "posting_date": ["<", filters.period_from]}
    rows = frappe.get_all("Cash Balance", filters=reg_filters, fields=["amount", "direction"], limit_page_length=0)
    return sum(_signed(r) for r in rows)


def _movements(filters):
    reg_filters = {
        **_dimension_filters(filters),
        "posting_date": ["between", [filters.period_from, filters.period_to]],
    }
    return frappe.get_all(
        "Cash Balance",
        filters=reg_filters,
        fields=[
            "posting_date", "posting_time", "registrar_type", "registrar", "line_no", "organization", "cash_account",
            "cash_flow_item", "counterparty", "amount", "direction",
        ],
        limit_page_length=0,
    )


def _new_node(label, row_type, **extra):
    return {"label": label, "row_type": row_type, "totals": {}, "children": {}, **extra}


def _add(node, key, value):
    node["totals"][key] = node["totals"].get(key, 0.0) + value


def _flatten(node, indent, rows, month_keys, parent_key=None):
    key = {**(parent_key or {}), **{f: node[f] for f in KEY_FIELDS if node.get(f)}}
    row = {
        "row_key": key,
        "label": node["label"],
        "indent": indent,
        "row_type": node["row_type"],
        "receipt": flt(node["totals"].get("receipt"), 2),
        "payment": flt(node["totals"].get("payment"), 2),
    }
    row["net"] = flt(row["receipt"] - row["payment"], 2)
    for month in month_keys:
        row[month] = flt(node["totals"].get(month), 2)
    for field in KEY_FIELDS:
        if node.get(field):
            row[field] = node[field]
    if node.get("bo_document"):
        row["bo_document"] = node["bo_document"]  # «Документ-реєстратор»: a double click opens the document
    rows.append(row)
    for child in sorted(node["children"].values(), key=_child_order):
        _flatten(child, indent + 1, rows, month_keys, key)


def _child_order(node):
    """The order of the rows of a group: the documents («Документ-реєстратор») by their moment, the rest by `order`
    and the label."""
    return (node.get("moment") or ("", ""), node.get("order", 0), node["label"])


def hidden_items_of(filters):
    """Service items kept out of the report: «Початковий залишок» always, «Переміщення коштів» unless asked."""
    from beeone_app.money.data.cash_flow_items import get_predefined

    def predefined(key):
        try:
            return get_predefined(key)
        except KeyError:
            return None

    hidden = {predefined("opening_balance")}
    if not int(filters.get("include_transfers") or 0):
        hidden.add(predefined("transfer"))
    hidden.discard(None)
    return hidden


def _predefined_opening():
    from beeone_app.money.data.cash_flow_items import get_predefined

    try:
        return get_predefined("opening_balance")
    except KeyError:
        return None


def item_set_of(filters):
    from beeone_app.money.report.cash_flow_report.cash_flow_report_form import get_item_set

    return set(get_item_set(filters)) if filters.get("cash_flow_item") else None


def selected_movements(movements, filters, hidden_items, item_set, cache=None):
    """Movements that pass the report's parameters; yields (movement, item info or None)."""
    cache = {} if cache is None else cache
    for mv in movements:
        item = mv.cash_flow_item
        if item and item in hidden_items:
            continue
        if item_set is not None and item not in item_set:
            continue
        info = _item_info(item, cache) if item else None
        activity = info.cash_flow_activity if info else None
        if filters.get("cash_flow_activity") and activity != filters.cash_flow_activity:
            continue
        if filters.get("counterparty") and mv.counterparty != filters.counterparty:
            continue
        yield mv, info


REPORT = "Cash Flow Report"
DIMENSIONS = (
    ("organization", "Organization"),
    ("cash_account", "Cash Account"),
    ("cash_flow_activity", "Cash Flow Activity"),
    ("cash_flow_item", "Cash Flow Item"),
    ("counterparty", "Counterparty"),
    ("registrar", "Документ-реєстратор"),
)


def default_levels(filters):
    """The levels of the grouping flags of the parameters and the variant: [account →] activity → item → counterparty."""
    levels = ["cash_account"] if _flag(filters, "group_by_account", False) else []
    if _flag(filters, "group_by_activity", True):
        levels.append("cash_flow_activity")
    levels.append("cash_flow_item")
    if _flag(filters, "group_by_counterparty", True):
        levels.append("counterparty")
    return levels


def get_report_structure(filters=None):
    """The tab «Структура»: the levels of the grouping flags by default (activity → item → counterparty); the item
    level always shows its groups. The resources are the receipt over the payment and the balance at the start over
    the one at the end."""
    from beeone_app.ledger.report import structure

    return structure.declare(
        DIMENSIONS,
        default_levels(frappe._dict(filters or {})),
        [
            ("turnover", "Turnover", (("receipt", "Receipt"), ("payment", "Payment"))),
            ("balance", "Balance", (("opening", "Opening Balance"), ("closing", "Closing Balance"))),
        ],
    )


def _build_tree(movements, filters, hidden_items, item_set):
    cache, root = {}, _new_node("", "root")
    levels = filters.get("_levels") or default_levels(filters)
    by_months = _is_by_months(filters)
    counterparty_titles = {}
    registrar_titles = {}
    if "registrar" in levels:
        from beeone_app.administration.report import registrar_level

        # «Документ-реєстратор»: the movements by the documents that made them, shown as in 1C, in their order
        registrar_titles = registrar_level.titles({f"{mv.registrar_type}{registrar_level.SEP}{mv.registrar}" for mv in movements})

    totals = {"receipt": 0.0, "payment": 0.0}
    for mv, info in selected_movements(movements, filters, hidden_items, item_set, cache):
        item = mv.cash_flow_item
        activity = info.cash_flow_activity if info else None

        amount = _signed(mv)
        parts = {"receipt": amount if amount > 0 else 0.0, "payment": -amount if amount < 0 else 0.0}
        if by_months:
            date = getdate(mv.posting_date)
            parts[_month_key(date.year, date.month)] = amount
        totals["receipt"] += parts["receipt"]
        totals["payment"] += parts["payment"]

        path = []
        for level in levels:
            if level == "organization":
                org = mv.organization
                path.append((("organization", org), _title_of("Organization", org, "title") or _(NO_ORGANIZATION),
                             "organization", {"organization": org} if org else {}, 1 if org is None else 0))
            elif level == "cash_account":
                path.append((("account", mv.cash_account), mv.cash_account, "account", {"cash_account": mv.cash_account}, 0))
            elif level == "cash_flow_activity" and item:
                label = ACTIVITY_LABELS.get(activity, NO_ACTIVITY)
                order = list(ACTIVITY_LABELS).index(activity) if activity in ACTIVITY_LABELS else 9
                path.append((("activity", activity), label, "activity", {"cash_flow_activity": activity}, order))
            elif level == "cash_flow_item" and item:
                chain = _item_chain(item, cache)
                for index, name in enumerate(chain):
                    kind = "item" if index == len(chain) - 1 else "group"
                    path.append((("item", name), _item_info(name, cache).title, kind, {"cash_flow_item": name}, 0))
            elif level == "cash_flow_item":
                path.append((("item", None), NO_ITEM, "item", {}, 99))
            elif level == "counterparty":
                cp = mv.counterparty
                if cp and cp not in counterparty_titles:
                    counterparty_titles[cp] = frappe.db.get_value("Counterparty", cp, "counterparty_name") or cp
                path.append(
                    (("counterparty", cp), counterparty_titles.get(cp, NO_COUNTERPARTY), "counterparty",
                     {"counterparty": cp} if cp else {}, 1 if cp is None else 0)
                )
            elif level == "registrar":
                value = f"{mv.registrar_type}{registrar_level.SEP}{mv.registrar}"
                title = registrar_titles.get(value, mv.registrar)
                path.append((("registrar", value), title, "registrar",
                             {"bo_document": registrar_level.document(value, title)}, 0))

        node = root
        for key, label, kind, extra, order in path:
            node = node["children"].setdefault(key, _new_node(label, kind, order=order, **extra))
            if kind == "registrar":
                moment = (str(mv.posting_date), str(mv.posting_time or ""))
                node["moment"] = min(node.get("moment") or moment, moment)
            for field, value in parts.items():
                _add(node, field, value)
    return root, totals


def execute(filters=None):
    """The report with the tab «Структура» of the user: the levels and the resources «one under another»."""
    from beeone_app.ledger.report import structure

    settings = structure.settings_of(REPORT)
    columns, rows = report_rows(filters, settings)
    return structure.stack(columns, rows, get_report_structure(filters), settings)


def report_rows(filters=None, settings=None):
    """Return columns and rows: activity -> item (with groups) -> counterparty, then the report total. The levels the
    user chose in the tab «Структура» replace those of the grouping flags of the variant."""
    _check_access()
    from beeone_app.ledger.report import structure
    from beeone_app.money.report.cash_flow_report.variants import apply as apply_variant

    filters = apply_variant(frappe._dict(filters or {}))
    validate_filters(filters)
    filters._levels = structure.chosen_levels(get_report_structure(filters), settings or structure.settings_of(REPORT))

    from beeone_app.money.report.cash_flow_report.cash_flow_report_form import validate_params

    validate_params(filters)

    hidden_items = hidden_items_of(filters)
    item_set = item_set_of(filters)

    by_months = _is_by_months(filters)
    month_columns = _month_columns(filters) if by_months else []
    month_keys = [c["fieldname"] for c in month_columns]
    columns = [deepcopy(LABEL_COLUMN), *get_columns(filters), *month_columns]

    movements = _movements(filters)
    root, totals = _build_tree(movements, filters, hidden_items, item_set)
    rows = []
    for child in sorted(root["children"].values(), key=_child_order):
        _flatten(child, 0, rows, month_keys)

    opening = flt(_opening(filters), 2)
    period_delta = sum(_signed(mv) for mv in movements)
    opening_items_set = {i for i in (_predefined_opening(),) if i}
    opening_items = sum(_signed(mv) for mv in movements if mv.cash_flow_item and mv.cash_flow_item in opening_items_set)
    total = {
        "label": _("Разом"),
        "indent": 0,
        "row_type": "total",
        "receipt": flt(totals["receipt"], 2),
        "payment": flt(totals["payment"], 2),
        "opening": opening,
        "closing": flt(opening + period_delta, 2),
    }
    total["net"] = flt(total["receipt"] - total["payment"], 2)
    for key in month_keys:
        total[key] = flt(sum(r.get(key, 0) for r in rows if r["indent"] == 0 and r["row_type"] != "total"), 2)
    if flt(opening_items, 2):
        total["note"] = f"{NOTE_OPENING}: {flt(opening_items, 2):.2f}"
    rows.append(total)
    _format_rows(rows, month_keys)
    return columns, rows


# --- GRO-317: formatting, header, export, correctness check ---------------------------------------------------

NEGATIVE = "negative"
BOLD_TYPES = ("activity", "total")
TONE_FIELDS = (*MONEY_FIELDS, "opening", "closing")
TITLE = "Рух грошових коштів"
CHECK_TOLERANCE = 0.005


def _format_rows(rows, month_keys=()):
    """Service keys of the formatting: `tones` (a negative figure → «negative», `_level` = grey step) and `bold`
    (activity subtotals and the report total)."""
    from frappe.beeone import report_tones

    depth = report_tones.depth(r.get("indent") for r in rows)
    for row in rows:
        row["tones"] = {f: NEGATIVE for f in (*TONE_FIELDS, *month_keys) if report_tones.is_negative(row.get(f))}
        row["tones"]["_level"] = report_tones.step(row.get("indent") or 0, depth)
        row["bold"] = 1 if row.get("row_type") in BOLD_TYPES else 0


def _predefined(key):
    from beeone_app.money.data.cash_flow_items import get_predefined

    try:
        return get_predefined(key)
    except KeyError:
        return None


def _loads(value):
    import json

    return json.loads(value) if isinstance(value, str) else value


def _title_of(doctype, name, field):
    return (frappe.db.get_value(doctype, name, field) or name) if name else None


def header(filters=None):
    """Header of the report: title, period and the filters (an empty filter → «Усі»)."""
    filters = frappe._dict(_loads(filters) or {})
    all_ = _("Усі")
    p_from, p_to = filters.get("period_from"), filters.get("period_to")
    period = f"{formatdate(p_from, 'dd.mm.yyyy')} — {formatdate(p_to, 'dd.mm.yyyy')}" if p_from and p_to else ""
    kind = filters.get("cash_kind")
    kind_labels = {"cash": _("Готівка"), "bank": _("Безготівкові")}
    account = filters.get("cash_account")
    item = filters.get("cash_flow_item")
    activity = filters.get("cash_flow_activity")
    parts = {
        "period": period,
        "organization": _title_of("Organization", filters.get("organization"), "title") or all_,
        "cash_kind": kind_labels.get(kind, kind) if kind else all_,
        "cash_account": (frappe.db.get_value(CASH_ACCOUNT_DOCTYPES.get(kind), account, "title") or account) if account and kind in CASH_ACCOUNT_DOCTYPES else (account or all_),
        "counterparty": _title_of("Counterparty", filters.get("counterparty"), "counterparty_name") or all_,
        "cash_flow_item": _title_of("Cash Flow Item", item, "title") or all_,
        "cash_flow_activity": _(ACTIVITY_LABELS.get(activity, activity)) if activity else all_,
        "include_transfers": _("Так") if int(filters.get("include_transfers") or 0) else _("Ні"),
    }
    lines = [
        f"{_('Період')}: {parts['period']}",
        f"{_('Організація')}: {parts['organization']}",
        f"{_('Тип грошових коштів')}: {parts['cash_kind']}",
        f"{_('Каса / рахунок')}: {parts['cash_account']}",
        f"{_('Контрагент')}: {parts['counterparty']}",
        f"{_('Стаття руху')}: {parts['cash_flow_item']}",
        f"{_('Вид діяльності')}: {parts['cash_flow_activity']}",
        f"{_('Включати переміщення')}: {parts['include_transfers']}",
    ]
    return {"title": _(TITLE), "lines": lines, "text": " · ".join([_(TITLE), *lines]), **parts}


@frappe.whitelist()
def get_header(filters=None):
    _check_access()
    return header(filters)


def table_model(filters=None):
    """Table model of `frappe.beeone.report_export`: the rows as the screen shows them."""
    from frappe.beeone import report_tones

    filters = frappe._dict(_loads(filters) or {})
    columns, data = report_rows(filters)
    head = header(filters)
    rows = []
    for row in data:
        is_total = row.get("row_type") == "total"
        rows.append(
            {
                "kind": "total" if is_total else "group",
                "level": row.get("indent") or 0,
                "bold": bool(row.get("bold")),
                "cells": {c["fieldname"]: row.get(c["fieldname"]) for c in columns},
                "format": {f: {"color": report_tones.NEGATIVE} for f, tone in row["tones"].items() if tone == NEGATIVE},
            }
        )
    return {
        "title": head["title"],
        "lines": head["lines"],
        "columns": [
            {
                "key": c["fieldname"],
                "label": _(c["label"]),
                "kind": "label" if c["fieldname"] == "label" else "money" if c.get("fieldtype") == "Currency" else "text",
            }
            for c in columns
        ],
        "rows": rows,
    }


def export(filters=None, file_type="xlsx"):
    """(file name, content) of the report in Excel or PDF."""
    from frappe.beeone import report_export

    _check_access()
    table = table_model(filters)
    if file_type == "pdf":
        return "cash_flow_report.pdf", report_export.to_pdf(table)
    if file_type == "xlsx":
        return "cash_flow_report.xlsx", report_export.to_xlsx(table)
    frappe.throw(_("Невірний формат експорту"))


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    name, content = export(filters, file_type)
    frappe.response["filename"] = name
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


def _check(key, label, left, right, note=None):
    left, right = flt(left, 2), flt(right, 2)
    diff = flt(left - right, 2)
    return {"key": key, "label": label, "left": left, "right": right, "diff": diff, "ok": abs(diff) < CHECK_TOLERANCE, "skipped": False, "note": note}


def _skipped(key, label, note):
    return {"key": key, "label": label, "left": None, "right": None, "diff": None, "ok": True, "skipped": True, "note": note}


def _service_turnovers(movements, items):
    """(receipt, payment) of the movements of the given cash flow items."""
    receipt = payment = 0.0
    for mv in movements:
        if mv.cash_flow_item and mv.cash_flow_item in items:
            amount = _signed(mv)
            receipt += max(amount, 0.0)
            payment += max(-amount, 0.0)
    return receipt, payment


@frappe.whitelist()
def verify(filters=None, rows=None):
    """Correctness check of the report (docs «Перевірка правильності»).

    (а) `closing − opening = Σ net` of all movements, transfers included; the movements of the service items
        hidden from the report are added back. With all cash boxes and accounts selected the transfers sum to 0.
    (б) `receipt`/`payment` of the report total = turnovers of the «Залишки грошових коштів» report under the
        same parameters, less the service items it includes (`opening_balance`, `transfer`) — the difference
        is returned as `explained`.
    `rows` — the report rows to check (default: the rows of `execute`); a distorted total gives a discrepancy.
    """
    _check_access()
    filters = frappe._dict(_loads(filters) or {})
    if rows is None:
        _, rows = report_rows(frappe._dict(filters))
    rows = _loads(rows)
    total = next((r for r in rows if r.get("row_type") == "total"), None) or rows[-1]

    flt_filters = apply_variant_filters(filters)
    movements = _movements(flt_filters)
    hidden = hidden_items_of(flt_filters)
    narrowed = any(filters.get(k) for k in ("cash_flow_item", "cash_flow_activity", "counterparty"))
    all_accounts = not filters.get("cash_account") and not filters.get("cash_kind")
    transfer_item = _predefined("transfer")
    checks = []

    transfers_net = sum(_signed(mv) for mv in movements if transfer_item and mv.cash_flow_item == transfer_item)
    label_a = _("Залишок на кінець − залишок на початок = Σ чистого руху")
    if narrowed:
        checks.append(_skipped("closing_minus_opening", label_a, _("Задано відбір за статтею, видом діяльності або контрагентом")))
    else:
        hidden_net = sum(_signed(mv) for mv in movements if mv.cash_flow_item and mv.cash_flow_item in hidden)
        checks.append(
            _check(
                "closing_minus_opening",
                label_a,
                flt(total.get("closing")) - flt(total.get("opening")),
                flt(total.get("net")) + hidden_net,
            )
        )
    label_t = _("Переміщення між касами взаємно зануляються")
    if all_accounts:
        checks.append(_check("transfers_zero", label_t, transfers_net, 0))
    else:
        checks.append(_skipped("transfers_zero", label_t, _("Вибрано не всі каси й рахунки: переміщення можуть бути ненульовими")))

    label_b = _("Підсумок за період = обороти звіту «Залишки грошових коштів»")
    if narrowed:
        checks.append(_skipped("cash_balance_turnovers", label_b, _("Звіт «Залишки грошових коштів» не має таких відборів")))
        explained = None
    else:
        from beeone_app.money.report.cash_balance_report.cash_balance_report import report_rows as balance_execute

        balance_filters = {k: filters.get(k) for k in ("period_from", "period_to", "organization", "cash_kind", "cash_account") if filters.get(k)}
        _cols, balance_rows = balance_execute(balance_filters)
        balance_total = balance_rows[-1] if balance_rows else {}
        excluded_receipt, excluded_payment = _service_turnovers(movements, hidden)
        checks.append(
            _check("receipt", _("Надходження") + ": " + label_b, total.get("receipt"), flt(balance_total.get("receipt")) - excluded_receipt)
        )
        checks.append(
            _check("payment", _("Виплати") + ": " + label_b, total.get("payment"), flt(balance_total.get("expense")) - excluded_payment)
        )
        explained = {"receipt": flt(excluded_receipt, 2), "payment": flt(excluded_payment, 2)}

    return {
        "ok": all(c["ok"] for c in checks),
        "checks": checks,
        "transfers_net": flt(transfers_net, 2),
        "explained": explained,
    }


def apply_variant_filters(filters):
    from beeone_app.money.report.cash_flow_report.variants import apply as apply_variant

    return apply_variant(frappe._dict(filters))


@frappe.whitelist()
def run_selfcheck(filters=None):
    return verify(filters)
