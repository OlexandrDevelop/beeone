"""GRO-020 report structure: Cash Flow Report (direct method).

GRO-315 calculates the rows: activity -> item (with groups) -> counterparty over
the turnovers of the `Cash Balance` register in the accounting currency. Parameter
dependencies are GRO-314, variants and drill-down GRO-316.
"""

from copy import deepcopy
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, get_last_day, getdate, nowdate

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
BY_MONTHS = ("by_months", "За місяцями")
LABEL_COLUMN = {"fieldname": "label", "label": "Item", "fieldtype": "Data", "width": 320}
NOTE_OPENING = "у т.ч. початкові залишки"
MONEY_FIELDS = ("receipt", "payment", "net")
KEY_FIELDS = ("cash_account", "cash_flow_activity", "cash_flow_item", "counterparty")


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
    """Amount of a register row: positive for a receipt, negative for an expense."""
    amount = flt(row.amount)
    if row.direction == "expense" and amount > 0:
        return -amount
    return amount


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
            "posting_date", "posting_time", "registrar_type", "registrar", "line_no", "cash_account",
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
    for field in ("cash_account", "cash_flow_activity", "cash_flow_item", "counterparty"):
        if node.get(field):
            row[field] = node[field]
    rows.append(row)
    for child in sorted(node["children"].values(), key=lambda n: (n.get("order", 0), n["label"])):
        _flatten(child, indent + 1, rows, month_keys, key)


def hidden_items_of(filters):
    """Service items kept out of the report: «Початковий залишок» always, «Переміщення коштів» unless asked."""
    from hivefirm.money.data.cash_flow_items import get_predefined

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
    from hivefirm.money.data.cash_flow_items import get_predefined

    try:
        return get_predefined("opening_balance")
    except KeyError:
        return None


def item_set_of(filters):
    from hivefirm.money.report.cash_flow_report.cash_flow_report_form import get_item_set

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


def _build_tree(movements, filters, hidden_items, item_set):
    cache, root = {}, _new_node("", "root")
    by_activity = _flag(filters, "group_by_activity", True)
    by_counterparty = _flag(filters, "group_by_counterparty", True)
    by_account = _flag(filters, "group_by_account", False)
    by_months = _is_by_months(filters)
    counterparty_titles = {}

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
        if by_account:
            path.append((("account", mv.cash_account), mv.cash_account, "account", {"cash_account": mv.cash_account}, 0))
        if by_activity and item:
            label = ACTIVITY_LABELS.get(activity, NO_ACTIVITY)
            order = list(ACTIVITY_LABELS).index(activity) if activity in ACTIVITY_LABELS else 9
            path.append((("activity", activity), label, "activity", {"cash_flow_activity": activity}, order))
        if item:
            chain = _item_chain(item, cache)
            for index, name in enumerate(chain):
                kind = "item" if index == len(chain) - 1 else "group"
                path.append((("item", name), _item_info(name, cache).title, kind, {"cash_flow_item": name}, 0))
        else:
            path.append((("item", None), NO_ITEM, "item", {}, 99))
        if by_counterparty:
            cp = mv.counterparty
            if cp and cp not in counterparty_titles:
                counterparty_titles[cp] = frappe.db.get_value("Counterparty", cp, "counterparty_name") or cp
            path.append(
                (("counterparty", cp), counterparty_titles.get(cp, NO_COUNTERPARTY), "counterparty",
                 {"counterparty": cp} if cp else {}, 1 if cp is None else 0)
            )

        node = root
        for key, label, kind, extra, order in path:
            node = node["children"].setdefault(key, _new_node(label, kind, order=order, **extra))
            for field, value in parts.items():
                _add(node, field, value)
    return root, totals


def execute(filters=None):
    """Return columns and rows: activity -> item (with groups) -> counterparty, then the report total."""
    _check_access()
    from hivefirm.money.report.cash_flow_report.variants import apply as apply_variant

    filters = apply_variant(frappe._dict(filters or {}))
    validate_filters(filters)

    from hivefirm.money.report.cash_flow_report.cash_flow_report_form import validate_params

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
    for child in sorted(root["children"].values(), key=lambda n: (n.get("order", 0), n["label"])):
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
    return columns, rows
