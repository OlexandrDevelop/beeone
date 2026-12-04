"""GRO-019 report structure: Cash Balance Report (1C: Отчет «Денежные средства»).

Filter contract, defaults and server check (GRO-019) and the calculation (GRO-311): the tree
organization -> cash kind -> cash box / account -> currency with opening, receipt, expense, closing
and money in transit, composed by report_engine.compose over the Cash Balance and Acquiring
Settlements registers. Variants and drill-down belong to GRO-312; layout (red negative closing, bold totals),
header, Excel/PDF export and the control ratios `verify` are GRO-313.
"""

import json


import frappe
from frappe.utils import add_days, flt, formatdate, getdate, today

from beeone_app.administration.report import registrar_level

CASH_KINDS = ("cash", "bank")
AMOUNT_IN_VALUES = ("cash_currency", "base_currency")

MESSAGE_PERIOD_REQUIRED = "Вкажіть період звіту"
MESSAGE_PERIOD_ORDER = "Дата початку періоду пізніша за дату кінця"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_CASH_KIND = "Невірний тип грошових коштів"
IN_TRANSIT_VARIANT = "Гроші в дорозі"  # variants.IN_TRANSIT
MESSAGE_AMOUNT_IN = "Невірне значення «Показувати в валюті»"


def get_default_filters():
    """Default parameters: the current month to date, base currency, transit money when acquiring is on."""
    from beeone_app.company.settings import is_enabled

    current = getdate(today())
    return {
        "period_from": current.replace(day=1),
        "period_to": current,
        "amount_in": "base_currency",
        "show_in_transit": 1 if is_enabled("use_acquiring") else 0,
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
    """Server check of the parameters: required ones, period order, enumerations, organization access."""
    filters = frappe._dict(filters or {})
    if not filters.get("period_from") or not filters.get("period_to"):
        frappe.throw(MESSAGE_PERIOD_REQUIRED)
    if getdate(filters.period_from) > getdate(filters.period_to):
        frappe.throw(MESSAGE_PERIOD_ORDER)
    if filters.get("cash_kind") and filters.cash_kind not in CASH_KINDS:
        frappe.throw(MESSAGE_CASH_KIND)
    if not filters.get("amount_in"):
        filters.amount_in = "base_currency"
    if filters.amount_in not in AMOUNT_IN_VALUES:
        frappe.throw(MESSAGE_AMOUNT_IN)
    organization = filters.get("organization")
    if organization:
        allowed = _allowed_organizations()
        if allowed is not None and organization not in allowed:
            frappe.throw(MESSAGE_ORGANIZATION)
    return filters


KIND_LABELS = {"cash": "Готівка", "bank": "Безготівкові", "transit": "Гроші в дорозі"}
KIND_ORDER = {"cash": 0, "bank": 1, "transit": 2}
LEVELS = ("organization", "cash_kind", "cash_account", "currency")
MEASURES = ("opening", "receipt", "expense", "closing", "in_transit")
LABELS = {"organization": "Організація", "cash_kind": "Тип", "cash_account": "Каса/рахунок", "currency": "Валюта"}


def get_columns(filters=None):
    filters = frappe._dict(filters or {})
    columns = [{"fieldname": "label", "label": "Показник", "fieldtype": "Data", "width": 300}]
    for key, label in (
        ("opening", "Початковий залишок"),
        ("receipt", "Надходження"),
        ("expense", "Видаток"),
        ("closing", "Кінцевий залишок"),
        ("in_transit", "Гроші в дорозі"),
    ):
        if key == "in_transit" and not filters.get("show_in_transit"):
            continue
        columns.append({"fieldname": key, "label": label, "fieldtype": "Float", "precision": 2, "width": 140})
    return columns


def _grouping_fields(filters):
    """Group fields outermost first: the user's `group_by` order or the default; currency only for «Валюта каси»."""
    fields = list(filters.get("group_by") or LEVELS)
    fields = [f for f in fields if f in LEVELS or f in ("cash_flow_item", "acquiring_terminal", registrar_level.KEY)]
    if filters.get("add_cash_flow_item") and "cash_flow_item" not in fields:
        fields.append("cash_flow_item")
    if filters.amount_in != "cash_currency":
        fields = [f for f in fields if f != "currency"]
    elif "currency" not in fields:
        fields.append("currency")
    return fields


def _sums(doctype, conditions, fields, amount_field, extra=()):
    """Register rows summed by the fields and direction, under the user's row level permissions."""
    return frappe.get_list(
        doctype,
        filters=conditions,
        fields=[*fields, "direction", {"SUM": amount_field, "as": "total"}, *extra],
        group_by=", ".join([*fields, "direction"]),
        limit_page_length=0,
    )


def _register_filters(filters):
    conditions = []
    for key in ("organization", "cash_kind", "cash_account", "currency"):
        if filters.get(key):
            conditions.append([key, "=", filters[key]])
    return conditions


def _collect(filters, keys, amount_field, by_registrar=False):
    """{key tuple: {opening, receipt, expense}} from the Cash Balance register. `by_registrar`: the key ends with the
    registrar of the movements of the period ("" for the balance before it, registrar_level) and the slot carries the
    moment of the document (`_reg_date`, `_reg_time`)."""
    base = _register_filters(filters)
    result = {}

    def slot(row, registrar=None):
        key = tuple(row.get(k) for k in keys) + ((registrar or "",) if by_registrar else ())
        return result.setdefault(key, {"opening": 0, "receipt": 0, "expense": 0})

    for row in _sums("Cash Balance", base + [["posting_date", "<", filters.period_from]], keys, amount_field):
        slot(row)["opening"] += flt(row.total)  # the stored amount is signed: an expense is negative
    period = base + [["posting_date", "between", [filters.period_from, filters.period_to]]]
    fields, extra = list(keys), ()
    if by_registrar:
        fields += ["registrar_type", "registrar"]
        extra = ({"MIN": "posting_date", "as": "_reg_date"}, {"MIN": "posting_time", "as": "_reg_time"})
    for row in _sums("Cash Balance", period, fields, amount_field, extra):
        target = slot(row, f"{row.registrar_type}{registrar_level.SEP}{row.registrar}" if by_registrar else None)
        # the report shows the expense as a positive number
        target[row.direction] += flt(row.total) * (1 if row.direction == "receipt" else -1)
        if by_registrar:
            moment = (str(row._reg_date or ""), str(row._reg_time or ""))
            if not target.get("_reg_date") or moment < (target["_reg_date"], target["_reg_time"]):
                target["_reg_date"], target["_reg_time"] = moment
    return result


def _transit(filters, amount_field):
    """Acquiring Settlements balance at the end of period_to by organization / agreement / currency."""
    if filters.get("cash_kind") or filters.get("cash_account"):
        return []
    conditions = [["posting_date", "<=", filters.period_to]]
    for key in ("organization", "currency"):
        if filters.get(key):
            conditions.append([key, "=", filters[key]])
    keys = ["organization", "acquiring_terminal", "currency"]
    rows = frappe.get_list(
        "Acquiring Settlements",
        filters=conditions,
        fields=[*keys, "direction", {"SUM": amount_field, "as": "total"}],
        group_by=", ".join([*keys, "direction"]),
        limit_page_length=0,
    )
    balances = {}
    for row in rows:
        key = (row.organization, row.acquiring_terminal, row.currency)
        balances[key] = balances.get(key, 0) + flt(row.total)
    return [
        {
            "organization": org,
            "cash_kind": "transit",
            "cash_account": terminal,
            "acquiring_terminal": terminal,
            "currency": currency,
            "cash_flow_item": None,
            "opening": 0,
            "receipt": 0,
            "expense": 0,
            "closing": 0,
            "in_transit": value,
        }
        for (org, terminal, currency), value in balances.items()
        if value
    ]


def _build_rows(filters, by_registrar=False):
    cash_currency = filters.amount_in == "cash_currency"
    amount_field = "amount_currency" if cash_currency else "amount"
    keys = ["organization", "cash_kind", "cash_account", "currency", "cash_flow_item"]
    rows = []
    for key, values in _collect(filters, keys, amount_field, by_registrar).items():
        row = dict(zip([*keys, registrar_level.KEY] if by_registrar else keys, key))
        row.update(values)
        row["closing"] = values["opening"] + values["receipt"] - values["expense"]
        row["in_transit"] = 0
        if any(flt(row[m], 2) for m in ("opening", "receipt", "expense", "closing")):
            rows.append(row)
    if filters.get("variant") == IN_TRANSIT_VARIANT:
        rows = []  # the source of this variant is Acquiring Settlements only
    if filters.get("show_in_transit"):
        rows.extend(_transit(filters, amount_field))
    if by_registrar:
        for row in rows:  # the money in transit is a balance at the end: it has no document of the period
            row.setdefault(registrar_level.KEY, "")
    rows.sort(
        key=lambda r: (
            r["organization"] or "",
            KIND_ORDER.get(r["cash_kind"], 9),
            r["cash_account"] or "",
            r["currency"] or "",
            r["cash_flow_item"] or "",
        )
    )
    return rows


def _group_currencies(rows, fields):
    """{group id: set of currencies} with the ids report_engine.compose gives to groups."""
    result = {"total": set()}
    for row in rows:
        result["total"].add(row["currency"])
        parent = None
        for field in fields:
            node = f"{parent}/{row.get(field)}" if parent else str(row.get(field))
            result.setdefault(node, set()).add(row["currency"])
            parent = node
    return result


def _label(field):
    def label(value):
        if not value:
            return ""
        if field == "cash_kind":
            return KIND_LABELS.get(value, value or "")
        if field == "organization":
            return frappe.db.get_value("Organization", value, "title") or str(value)
        if field == "cash_account":
            title = frappe.db.get_value("Cash Box", value, "title")
            if not title:
                title = frappe.db.get_value("Bank Account", value, "title")  # Bank Account has no `account_name`
            return title or str(value)
        if field == "cash_flow_item":
            return frappe.db.get_value("Cash Flow Item", value, "title") or str(value)
        return str(value)

    return label


REPORT = "Cash Balance Report"
DIMENSION_LABELS = {**LABELS, "cash_flow_item": "Стаття руху грошей", registrar_level.KEY: registrar_level.LABEL}


def get_report_structure(filters=None):
    """The tab «Структура»: organization → type → cash box / account → currency by default (the currency is a level
    only in «Валюта каси»), the cash flow item may be added; the resources are the balance at the start over the one
    at the end and the receipt over the expense."""
    from beeone_app.ledger.report import structure

    return structure.declare(
        [(key, DIMENSION_LABELS[key]) for key in (*LEVELS, "cash_flow_item", registrar_level.KEY)],
        list(LEVELS),
        [
            ("balance", "Залишок", (("opening", "Початковий залишок"), ("closing", "Кінцевий залишок"))),
            ("turnover", "Обороти", (("receipt", "Надходження"), ("expense", "Видаток"))),
        ],
    )


def execute(filters=None):
    """The report with the tab «Структура» of the user: the levels and the resources «one under another»."""
    from beeone_app.ledger.report import structure

    settings = structure.settings_of(REPORT)
    columns, data = report_rows(filters, settings)
    return structure.stack(columns, data, get_report_structure(filters), settings)


def report_rows(filters=None, settings=None):
    """Validated filters -> (columns, rows): the tree with totals; `indent` is the nesting level. The levels the user
    chose in the tab «Структура» replace the grouping of the variant (a `group_by` given in the filters stays)."""
    from beeone_app.ledger.report import structure
    from beeone_app.money.report.cash_balance_report.cash_balance_report_form import validate_account

    from beeone_app.money.report.cash_balance_report.variants import apply as apply_variant, hidden_measures

    filters = frappe._dict(filters or {})
    given = bool(filters.get("group_by"))
    filters = validate_filters(apply_variant(filters))
    levels = None if given else structure.chosen_levels(get_report_structure(filters), settings or structure.settings_of(REPORT))
    if levels:
        filters.group_by = levels
    validate_account(filters)
    hidden = hidden_measures(filters)
    columns = [c for c in get_columns(filters) if c["fieldname"] not in hidden]
    fields = _grouping_fields(filters)
    by_registrar = registrar_level.KEY in fields
    rows = _build_rows(filters, by_registrar)
    labels = {f: _label(f) for f in fields}
    if by_registrar:
        # «Документ-реєстратор»: the documents as in 1C, in their order inside every group (compose keeps the order
        # of the rows, so the rows go in the order of the levels)
        titles = registrar_level.titles({r.get(registrar_level.KEY) or "" for r in rows})
        labels[registrar_level.KEY] = lambda value: titles.get(value or "", value)
        rows.sort(key=lambda r: tuple(_order_of(f, r) for f in fields))

    from frappe.beeone.report_engine import compose

    composed = compose(
        rows,
        groupings=[{"field": f, "label": labels[f], "order": "none"} for f in fields],
        measures=[{"field": m, "precision": 2} for m in MEASURES if m not in hidden],
        detail=False,
        total_label="Разом",
    )
    mixed = set()
    if filters.amount_in == "cash_currency":
        mixed = {node for node, currencies in _group_currencies(rows, fields).items() if len(currencies) > 1}
    show_transit = bool(filters.get("show_in_transit"))
    data = []
    for item in composed:
        row = {"label": item["label"], "indent": item["level"], "is_group": item["kind"] != "item"}
        row["is_total"] = item["kind"] == "total"
        row["bold"] = item["kind"] != "item"  # group and total rows are bold
        row["row_key"] = {k: v for k, v in ((item["drill"] or {}).get("filters") or {}).items() if k != registrar_level.KEY}
        if item["id"] not in mixed:
            for key in (m for m in MEASURES if m not in hidden):
                if key != "in_transit" or show_transit:
                    row[key] = item["values"][key]
        if by_registrar and item["kind"] == "group" and item["level"] == fields.index(registrar_level.KEY):
            row["bo_document"] = registrar_level.document(((item["drill"] or {}).get("filters") or {}).get(registrar_level.KEY), row["label"])
            row["_parent"] = item["parent"]
        data.append(row)
    if by_registrar:
        _run_registrars(data)
    for row in data:
        if flt(row.get("closing")) < 0:
            row["red"] = ["closing"]  # a negative closing balance is shown in red
    return columns, data


def _order_of(field, row):
    """The order of a row in the level `field` (with «Документ-реєстратор» among the levels)."""
    value = row.get(field)
    if field == registrar_level.KEY:
        return registrar_level.moment([row])
    if field == "cash_kind":
        return (KIND_ORDER.get(value, 9), "")
    return (0, str(value or ""))


def _run_registrars(data):
    """The balances of the documents of one group run, as in 1C: the opening of a document is the closing of the one
    before (registrar_level.run_balances); not over a group with several currencies (no figures there)."""
    siblings = {}
    for row in data:
        if "_parent" in row:
            siblings.setdefault(row.pop("_parent"), []).append(row)
    for nodes in siblings.values():
        if all("opening" in n and "closing" in n for n in nodes):
            for node in nodes:  # the turnover of a document (the variant «on a date» shows no receipt / expense)
                node["_turn"] = flt(node["closing"]) - flt(node["opening"])
            registrar_level.run_balances(nodes, (("opening", "_turn", "closing"),))
            for node in nodes:
                del node["_turn"]
                node["opening"], node["closing"] = flt(node["opening"], 2), flt(node["closing"], 2)


# GRO-313: header, Excel/PDF export, control ratios

TITLE = "Залишки грошових коштів"
ALL_ORGANIZATIONS = "Усі"
AMOUNT_IN_LABELS = {"cash_currency": "Валюта каси", "base_currency": "Валюта обліку"}
TOLERANCE = 0.005
MESSAGE_FORMULA = "closing ≠ opening + receipt − expense"
MESSAGE_REGISTER = "Σ closing за організацією ≠ залишок регістру Cash Balance"
MESSAGE_OSV = "Σ closing за організацією ≠ сальдо рахунків 30х/31х ОСВ"


def _prepared(filters):
    """Filters of a whitelisted call: parsed, with the defaults, the variant and the checks applied."""
    from beeone_app.money.report.cash_balance_report.variants import apply as apply_variant

    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = frappe._dict(filters or {})
    for key, value in get_default_filters().items():
        if filters.get(key) in (None, ""):
            filters[key] = value
    return validate_filters(apply_variant(filters))


def header_lines(filters):
    """Header lines under the title: period, organization and the active filters as text."""
    from beeone_app.money.report.cash_balance_report.cash_balance_report_form import KIND_DOCTYPES

    organization = filters.get("organization")
    if organization:
        organization = frappe.db.get_value("Organization", organization, "title") or organization
    lines = [
        f"Період: {formatdate(filters.period_from, 'dd.mm.yyyy')} — {formatdate(filters.period_to, 'dd.mm.yyyy')}",
        f"Організація: {organization or ALL_ORGANIZATIONS}",
    ]
    if filters.get("variant"):
        lines.append(f"Варіант: {filters.variant}")
    if filters.get("cash_kind"):
        lines.append(f"Тип грошових коштів: {KIND_LABELS[filters.cash_kind]}")
    if filters.get("cash_account"):
        lines.append(f"Каса/рахунок: {filters.cash_account}")
    if filters.get("currency"):
        lines.append(f"Валюта: {filters.currency}")
    if filters.get("show_in_transit"):
        lines.append("Показувати гроші в дорозі: так")
    lines.append(f"Показувати в валюті: {AMOUNT_IN_LABELS[filters.amount_in]}")
    return lines


@frappe.whitelist()
def get_header(filters=None):
    lines = header_lines(_prepared(filters))
    return {"title": TITLE, "lines": lines, "text": " · ".join(lines)}


def table_model(filters):
    """Table model of the platform `report_export`: the columns and rows as the screen shows them."""
    filters = _prepared(filters)
    columns, data = report_rows(filters)
    rows = [
        {
            "kind": "total" if row.get("is_total") else ("group" if row.get("is_group") else "item"),
            "level": row.get("indent") or 0,
            "bold": bool(row.get("bold")),
            "cells": dict(row),
            "format": {name: {"color": "#a50e0e"} for name in row.get("red", [])},
        }
        for row in data
    ]
    return {
        "title": TITLE,
        "lines": header_lines(filters),
        "columns": [
            {"key": c["fieldname"], "label": c["label"], "kind": "label" if c["fieldname"] == "label" else "money"}
            for c in columns
        ],
        "rows": rows,
        "message": None,
    }


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the report; the files are landscape."""
    from frappe.beeone import report_export as export

    table = table_model(filters)
    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"cash_balance_report.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


def _formula_gaps(rows, where):
    return [
        {"check": "formula", "where": where, "row": row.get("label") or row.get("cash_account"), "message": MESSAGE_FORMULA,
         "expected": expected, "actual": flt(row.get("closing"), 2)}
        for row in rows
        if "closing" in row
        for expected in [flt(flt(row.get("opening")) + flt(row.get("receipt")) - flt(row.get("expense")), 2)]
        if abs(expected - flt(row.get("closing"))) > TOLERANCE
    ]


def osv_balance(organization, at):
    """Σ of the balances of the accounts 30х/31х of the ledger in the accounting currency; None without postings."""
    from beeone_app.ledger import queries

    codes = [
        name
        for name in frappe.get_all("Ledger Account", pluck="name")
        if str(name).startswith(("30", "31"))
    ]
    if not codes:
        return None
    rows = queries.balance(organization, codes, getdate(at))
    if not rows:
        return None
    return sum(flt(row.get("amount")) for row in rows)


def verify(filters=None):
    """Control ratios; returns the list of discrepancies (empty when the report is right):
    closing = opening + receipt − expense in every row; Σ closing by organization (accounting currency, all
    cash desks and accounts) = the Cash Balance register balance, and = the accounts 30х/31х of the ledger
    when it has postings."""
    from beeone_app.money.queries import cash_balance_by_organization

    filters = _prepared(filters)
    _, data = report_rows(filters)
    rows = _build_rows(filters)
    gaps = _formula_gaps(data, "report") + _formula_gaps(rows, "rows")
    full = (
        filters.amount_in == "base_currency"
        and not any(filters.get(key) for key in ("cash_kind", "cash_account", "currency"))
        and filters.get("variant") != IN_TRANSIT_VARIANT
    )
    if not full:
        return gaps
    totals = {}
    for row in rows:
        if row["cash_kind"] in CASH_KINDS:
            totals[row["organization"]] = totals.get(row["organization"], 0) + flt(row["closing"])
    for organization, total in totals.items():
        balance = flt(cash_balance_by_organization(organization, filters.period_to))
        if abs(flt(total) - balance) > TOLERANCE:
            gaps.append({"check": "register", "where": organization, "message": MESSAGE_REGISTER,
                         "expected": flt(balance, 2), "actual": flt(total, 2)})
        osv = osv_balance(organization, filters.period_to)
        if osv is not None and abs(flt(total) - osv) > TOLERANCE:
            gaps.append({"check": "osv", "where": organization, "message": MESSAGE_OSV,
                         "expected": flt(osv, 2), "actual": flt(total, 2)})
    return gaps
