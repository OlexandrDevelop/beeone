"""PRD-173: drill-down, tones, header, export and self-check of the Sales Report.

Source: docs/продажі/звіт-продажі.md (Розшифровка, Оформлення, Перевірка правильності). The source of the cost is the
register «Запаси» (DocType `Stock`, docs/склад/регістр-запаси.md; the task text calls it `Inventory Register`).
"""

import calendar
import json

import frappe
from frappe import _
from frappe.beeone import report_tones
from frappe.utils import flt, formatdate, getdate

from beeone_app.sales.report.sales_report import compose as report_compose

REGISTER = "Sales Register"
STOCK_REGISTER = "Stock"
REPORT = "Sales Report"
DOCUMENT_DIMENSION = "sales_document"
QTY_COLUMN = "qty"
COST_COLUMN = "cost"
NEGATIVE = "negative"
UNCOSTED_MARK = "⚠"
UNCOSTED_HINT = "Собівартість не розрахована — виконайте закриття місяця"
ROLES = ("Менеджер з продажу", "Керівник", "Бухгалтер", "Адміністратор")
MONEY_FIELDS = ("amount", "vat_amount", "amount_with_vat", "discount_amount", "cost", "gross_profit")
FIGURES = ("qty", *MONEY_FIELDS, "margin_percent", "avg_price", "share_percent")
SELECTIONS = (
    ("counterparty_group", "Counterparty", _("Група контрагентів")),
    ("counterparty", "Counterparty", _("Контрагент")),
    ("item", "Item", _("Номенклатура")),
    ("category", "Item Category", _("Категорія номенклатури")),
    ("warehouse", "Business Unit", _("Склад")),
    ("department", "Business Unit", _("Підрозділ")),
    ("responsible", "Employee", _("Відповідальний")),
    ("business_line", "Business Line", _("Напрям діяльності")),
    ("customer_order", "Customer Order", _("Замовлення покупця")),
    ("discount_card", "Discount Card", _("Дисконтна картка")),
)


def _loads(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return value
    return value


def _as_list(value) -> list:
    if not value:
        return []
    return [value] if isinstance(value, str) else list(value)


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Недостатньо прав"), frappe.PermissionError)


# --- register conditions of a report row ---------------------------------------------------------------------


def period_range(kind, key):
    """First and last day of a period group key (`2026-11`, `2026-Q4`, `2026`, `2026-11-05`)."""
    key = str(key)
    if kind == "month":
        year, month = (int(part) for part in key.split("-"))
        return getdate(f"{year}-{month:02d}-01"), getdate(f"{year}-{month:02d}-{calendar.monthrange(year, month)[1]}")
    if kind == "quarter":
        year, quarter = key.split("-Q")
        first = (int(quarter) - 1) * 3 + 1
        last = first + 2
        year = int(year)
        return getdate(f"{year}-{first:02d}-01"), getdate(f"{year}-{last:02d}-{calendar.monthrange(year, last)[1]}")
    if kind == "year":
        return getdate(f"{key}-01-01"), getdate(f"{key}-12-31")
    return getdate(key), getdate(key)


def register_filters(filters, row_filters=None) -> dict:
    """`Sales Register` filters (a dict for `frappe.get_list` and for the list view) of the report parameters and,
    when given, of the grouping values of a row."""
    from beeone_app.sales.report.sales_report import filters as report_filters

    base = report_filters.to_register_filter(frappe._dict(report_filters.normalize(filters)))
    result = {}
    for field, value in base["dimensions"].items():
        result[field] = ["in", list(value)] if isinstance(value, (list, tuple, set)) else value
    for field, operator, value in base["conditions"]:
        result[field] = [operator, value]
    start, end = getdate(base["date_from"]), getdate(base["date_to"])

    for field, value in (row_filters or {}).items():
        if field in report_compose.PERIOD_DIMENSIONS:
            row_start, row_end = period_range(field, value)
            start, end = max(start, row_start), min(end, row_end)
        elif field == "item_group":
            items = frappe.get_all("Item", filters={"parent_item": value}, pluck="name") if value else []
            current = result.get("item")
            if isinstance(current, list):
                items = [i for i in items if i in current[1]]
            elif current:
                items = [i for i in items if i == current]
            result["item"] = ["in", items or ["\0"]]
        elif field in report_compose.REGISTER_DIMENSIONS:
            result[field] = value if value not in (None, "") else ["is", "not set"]
    result["posting_date"] = ["between", [str(start), str(end)]]
    return result


def row_documents(filters, row_filters) -> list:
    """Distinct registrar documents `(registrar_type, registrar)` of the register rows behind a report row."""
    frappe.has_permission(REGISTER, "read", throw=True)
    rows = frappe.get_list(
        REGISTER,
        filters=register_filters(filters, row_filters),
        fields=["registrar_type", "registrar"],
        group_by="registrar_type, registrar",
        order_by="registrar",
        limit_page_length=0,
    )
    return [(r.get("registrar_type"), r.get("registrar")) for r in rows]


def document_type(name):
    return frappe.db.get_value(REGISTER, {DOCUMENT_DIMENSION: name}, "sales_document_type")


# --- drill-down -----------------------------------------------------------------------------------------------


def drill(row, column=None, filters=None):
    """The route of a double click: `["Form", doctype, name]`, `["List", doctype, filters]` or, for a group row,
    `["Filters", row filters, next grouping level]`. A total row opens nothing (None).

    `row` is a row of the composed report (`drill` holds the grouping values of a group); `column` is the
    fieldname of the clicked column. The «Кількість» column opens the documents with the filters of the row, the
    «Собівартість» column the movements of the register «Запаси» of the row documents.
    """
    row = _loads(row) or {}
    filters = frappe._dict(_loads(filters) or {})
    target = row.get("drill")
    if not target:
        return None

    if target.get("doctype") and target.get("name"):
        return ["Form", target["doctype"], target["name"]]

    row_filters = target.get("filters") or {}
    if column == QTY_COLUMN:
        return ["List", REGISTER, register_filters(filters, row_filters)]
    if column == COST_COLUMN:
        return stock_route(filters, row_filters)

    levels = report_compose.check_group_by(filters.get("group_by"))
    depth = len(row_filters)
    if depth >= len(levels):
        if levels[depth - 1] == DOCUMENT_DIMENSION and row_filters.get(DOCUMENT_DIMENSION):
            name = row_filters[DOCUMENT_DIMENSION]
            doctype = document_type(name)
            if doctype:
                return ["Form", doctype, name]
        return ["List", REGISTER, register_filters(filters, row_filters)]
    return ["Filters", dict(row_filters), levels[depth]]


def stock_route(filters, row_filters):
    """The movements of the register «Запаси» written by the documents of the row (the source of the cost)."""
    documents = row_documents(filters, row_filters)
    stock_filters = {"registrar": ["in", sorted({name for _type, name in documents if name}) or ["\0"]]}
    types = sorted({kind for kind, _name in documents if kind})
    if types:
        stock_filters["registrar_type"] = ["in", types]
    return ["List", STOCK_REGISTER, stock_filters]


@frappe.whitelist()
def drilldown(row, column=None, filters=None):
    _check_access()
    return drill(row, column, filters)


# --- tones ----------------------------------------------------------------------------------------------------


def _values(row):
    return row.get("values") if isinstance(row.get("values"), dict) else row


def uncosted(row) -> bool:
    """`cost` = 0 and `amount` ≠ 0 (a missing cost — no right — is not «not calculated»)."""
    values = _values(row)
    cost = values.get("cost")
    return cost is not None and not flt(cost) and bool(flt(values.get("amount")))


def uncosted_marker(row):
    """`{"mark": "⚠", "hint": ...}` for a row with an uncalculated cost, otherwise None."""
    if not uncosted(row):
        return None
    return {"mark": UNCOSTED_MARK, "hint": _(UNCOSTED_HINT)}


def tones(row, depth=None) -> dict:
    """Tones of a row by field: `negative` for a negative figure; `_level` is the grey step of the group level
    (`report_tones`, `depth` — the number of levels of the report; without it 1 level → no fill)."""
    values = _values(row)
    result = {field: NEGATIVE for field in FIGURES if report_tones.is_negative(values.get(field))}
    level = row.get("level") if row.get("level") is not None else row.get("indent")
    result["_level"] = report_tones.step(level or 0, depth or 1)
    return result


# --- header ---------------------------------------------------------------------------------------------------


def period_text(filters):
    if filters.get("date_from") and filters.get("date_to"):
        return f"{formatdate(filters['date_from'], 'dd.mm.yyyy')} — {formatdate(filters['date_to'], 'dd.mm.yyyy')}"
    return ""


def currency_caption(filters):
    from beeone_app.company.settings import get_setting

    return filters.get("display_currency") or get_setting("accounting_currency") or ""


def header_parts(filters):
    organizations = []
    for name in _as_list(filters.get("organization")):
        organizations.append(frappe.db.get_value("Organization", name, "title") or name)
    selections = []
    for field, doctype, caption in SELECTIONS:
        names = _as_list(filters.get(field))
        if not names:
            continue
        # the title field of the DocType (Item has `item_name`, no `title`)
        title_field = frappe.get_meta(doctype).title_field or "name"
        titles = [frappe.db.get_value(doctype, n, title_field) or n for n in names]
        selections.append(f"{caption}: {', '.join(titles)}")
    return {
        "period": period_text(filters),
        "organization": ", ".join(organizations) or _("Усі"),
        "filters": selections,
        "currency": currency_caption(filters),
    }


class HeaderText(str):
    """Header text that also gives its parts by key."""

    def __new__(cls, text, **data):
        obj = super().__new__(cls, text)
        obj._data = dict(data)
        for key, value in data.items():
            setattr(obj, key, value)
        return obj

    def __getitem__(self, key):
        if isinstance(key, str):
            return self._data.get(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        return self._data.get(key, default)


def header(filters):
    """Header: title, organization, period `дд.мм.рррр — дд.мм.рррр`, the filled selections, the display currency."""
    filters = frappe._dict(_loads(filters) or {})
    parts = header_parts(filters)
    lines = [
        f"{_('Організація')}: {parts['organization']}",
        f"{_('Період')}: {parts['period']}",
        *parts["filters"],
        f"{_('Валюта')}: {parts['currency']}",
    ]
    return HeaderText(" · ".join([_("Продажі (аналіз)"), *lines]), lines=lines, title=_("Продажі (аналіз)"), **parts)


@frappe.whitelist()
def get_header(filters=None):
    _check_access()
    return header(filters)


# --- export ---------------------------------------------------------------------------------------------------


def table_model(filters):
    """Table model of `frappe.beeone.report_export`: the columns left by `show_vat`/`show_profit`, the rows as
    the screen shows them."""
    from beeone_app.sales.report.sales_report.sales_report import execute

    filters = frappe._dict(_loads(filters) or {})
    columns, data = execute(filters)
    head = header(filters)
    depth = report_tones.depth(row.get("indent") for row in data)
    rows = []
    for row in data:
        is_total = row.get("kind") == "total"
        rows.append(
            {
                "kind": "total" if is_total else "group",
                "level": row.get("indent") or 0,
                "bold": is_total,
                "cells": {c["fieldname"]: row.get(c["fieldname"]) for c in columns},
                "format": {name: {"color": report_tones.NEGATIVE} for name, tone in tones(row, depth).items() if tone == NEGATIVE},
            }
        )
    kinds = {"Currency": "money", "Float": "qty"}
    return {
        "title": head["title"],
        "lines": head["lines"],
        "columns": [
            {
                "key": c["fieldname"],
                "label": _(c["label"]),
                "kind": "label" if c["fieldname"] == "group" else kinds.get(c.get("fieldtype"), "text"),
            }
            for c in columns
        ],
        "rows": rows,
    }


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the report as the screen shows it."""
    from frappe.beeone import report_export as export

    _check_access()
    table = table_model(_loads(filters) or {})
    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"sales_report.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


# --- self-check -----------------------------------------------------------------------------------------------


def _check(label, left, right, precision=2):
    left, right = flt(left, precision), flt(right, precision)
    return {"label": label, "left": left, "right": right, "diff": flt(left - right, precision), "ok": left == right}


def _total(filters, group_by=None, columns_by=None):
    return report_compose.compose(filters, group_by if group_by is not None else [], columns_by)


def selfcheck(filters) -> list:
    """The four invariants of «Перевірка правильності»; each is `{"label", "left", "right", "diff", "ok"}`.

    1. Σ `amount` of the report = Σ `amount` of the register «Продажі» for the period with the same filters;
    2. Σ `amount` of the period = Σ `amount` by months;
    3. Σ without returns − Σ of returns = Σ with returns (returns are negative);
    4. gross profit = amount − cost on every level.
    """
    from beeone_app.sales.report.sales_report import filters as report_filters

    filters = frappe._dict(_loads(filters) or {})
    normalized = frappe._dict(report_filters.normalize(filters))
    register_filter = report_filters.to_register_filter(normalized)
    _qty, money = report_compose._display_factors(normalized)

    report = report_compose.compose(filters, filters.get("group_by"))
    register = sum(
        r["amount"]
        for r in report_compose.read_rows(register_filter, [])
    ) * money
    checks = [_check(_("Σ суми звіту = Σ оборотів регістра «Продажі»"), report["total"]["amount"], register)]

    monthly = report_compose.compose(filters, ["month"])
    checks.append(
        _check(_("Σ суми за період = Σ по місяцях"), report["total"]["amount"], sum(r["values"]["amount"] for r in monthly["rows"]))
    )

    with_returns = report_compose.compose({**filters, "include_returns": 1}, [])["total"]["amount"]
    without = report_compose.compose({**filters, "include_returns": 0}, [])["total"]["amount"]
    only_returns = flt(with_returns - without, 2)
    checks.append(_check(_("Σ без повернень + Σ повернень = Σ з поверненнями"), without + only_returns, with_returns))

    if report["total"].get("cost") is None:
        checks.append({"label": _("Прибуток = сума − собівартість"), "skipped": True, "ok": True})
    else:
        nodes = [*report["rows"], {"values": report["total"]}]
        broken = [n for n in nodes if flt(n["values"].get("gross_profit"), 2) != flt(n["values"]["amount"] - n["values"]["cost"], 2)]
        checks.append(
            {
                "label": _("Прибуток = сума − собівартість"),
                "left": len(nodes) - len(broken),
                "right": len(nodes),
                "diff": len(broken),
                "ok": not broken,
            }
        )
    return checks


@frappe.whitelist()
def run_selfcheck(filters=None):
    _check_access()
    return {"checks": selfcheck(_loads(filters) or {})}
