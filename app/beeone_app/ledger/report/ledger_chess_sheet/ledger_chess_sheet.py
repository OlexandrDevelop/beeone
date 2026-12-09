# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-240: Script Report «Ledger Chess Sheet» (Шахова відомість): the matrix Дт × Кт of the period.

Source of truth: docs/бухоблік/звіт-шахова-відомість.md. Rows are the debit accounts, the columns are the credit accounts,
a cell is the sum of the entries of the pair. One-sided off-balance entries never enter the matrix; ``off_balance`` adds a block.
"""

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, formatdate, get_first_day, get_last_day, getdate, today

from beeone_app.ledger.report import bands, structure
from beeone_app.ledger.report.ledger_journal import ledger_journal as journal

REPORT = "Ledger Chess Sheet"
ROLES = ("Бухгалтер", "Головний бухгалтер", "Адміністратор")
REGISTER = "Ledger Entry"

LEVEL_ACCOUNT = "Рахунок"
LEVEL_SUBACCOUNT = "Субрахунок"
LEVELS = (LEVEL_ACCOUNT, LEVEL_SUBACCOUNT)

VARIANT_MAIN, VARIANT_BY_SUBACCOUNT = "main", "by_subaccount"
VARIANT_LEVELS = {VARIANT_MAIN: LEVEL_ACCOUNT, VARIANT_BY_SUBACCOUNT: LEVEL_SUBACCOUNT}

TOTAL = "Усього"
HEADER = "Шахова відомість за {0} – {1}"
OFF_BALANCE_BLOCK = "Забалансові: оборот Дт / Кт"
PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ORGANIZATION = "Не вказано організації"
NO_LEDGER = "Організація {0} не веде бухгалтерський облік або недоступна"
NO_LEVEL = "Невідомий рівень рахунків: {0}"
NO_VARIANT = "Невідомий варіант звіту: {0}"
NO_ACCESS = "Немає доступу до звіту «Шахова відомість»"


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def organization_choices(on_date=None):
    """Organizations with accounting on the date that the user may see (as in the journal)."""
    return journal.organization_choices(on_date)


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    choices = organization_choices(day)
    organization = journal._main_organization()
    if organization and organization not in choices:
        organization = choices[0] if choices else None
    return {
        "date_from": get_first_day(day),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else (choices[:1] if choices else []),
        "accounts": [],
        "account_level": LEVEL_ACCOUNT,
        "off_balance": 0,
    }


def prepare_filters(filters):
    """Filters with the defaults, the organizations normalised and the level of the chosen variant."""
    filters = frappe._dict(filters or {})
    for key in ("organizations", "accounts"):
        if isinstance(filters.get(key), str) and filters[key].startswith("["):
            filters[key] = frappe.parse_json(filters[key])
    variant = filters.get("variant") or VARIANT_MAIN
    if variant not in VARIANT_LEVELS:
        frappe.throw(_(NO_VARIANT).format(variant))
    if variant != VARIANT_MAIN:
        filters.account_level = VARIANT_LEVELS[variant]
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    if isinstance(filters.organizations, str):
        filters.organizations = [filters.organizations]
    return filters


def validate_filters(filters):
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.account_level not in LEVELS:
        frappe.throw(_(NO_LEVEL).format(filters.account_level))
    if not filters.get("organizations"):
        frappe.throw(_(NO_ORGANIZATION))
    allowed = set(organization_choices(filters.date_to))
    for organization in filters.organizations:
        if organization not in allowed:
            frappe.throw(_(NO_LEDGER).format(organization))


def _account_info():
    """code -> (parent, name, off_balance) of every account."""
    rows = frappe.get_all("Ledger Account", fields=["name", "parent_account", "account_name", "off_balance"], as_list=True)
    return {code: (parent, title, int(off or 0)) for code, parent, title, off in rows}


def _root(code, info):
    """The first-level account of the code."""
    seen = set()
    while info.get(code, (None,))[0] and code not in seen:
        seen.add(code)
        code = info[code][0]
    return code


def read_pairs(filters, organizations):
    """Σ amount by the pair (debit account, credit account) of the period; the account filter takes entries touching it."""
    if not organizations:
        return []
    src = aq.Source(REGISTER)
    where = [f"{src.m['organization']} IN ({', '.join(['%s'] * len(organizations))})"]
    params = list(organizations)
    where.append(f"{src.date_field} >= %s AND {src.date_field} < %s")
    params.extend([getdate(filters.date_from), add_days(getdate(filters.date_to), 1)])
    accounts = journal._with_subaccounts(filters.get("accounts"))
    if accounts:
        marks = ", ".join(["%s"] * len(accounts))
        where.append(f"(account_dr IN ({marks}) OR account_cr IN ({marks}))")
        params.extend(accounts * 2)
    return frappe.db.sql(
        f"SELECT account_dr, account_cr, SUM(amount) AS amount FROM `tab{src.reg.register_doctype}` "
        f"WHERE {' AND '.join(where)} GROUP BY account_dr, account_cr",
        params,
        as_dict=True,
    )


def build_matrix(filters, organizations):
    """(matrix {dr: {cr: sum}}, off-balance {account: [dr, cr]}); the keys follow ``account_level`` (the rows are the
    subaccounts when the levels of the tab «Структура» group them)."""
    info = _account_info()
    by_account = filters.account_level == LEVEL_ACCOUNT
    wanted = set(journal._with_subaccounts(filters.get("accounts")))
    key = (lambda code: _root(code, info)) if by_account else (lambda code: code)
    row_key = (lambda code: code) if filters.get("_levels") else key
    matrix, off = {}, {}
    for row in read_pairs(filters, organizations):
        dr, cr, amount = row.account_dr, row.account_cr, flt(row.amount)
        dr_off = bool(dr) and info.get(dr, (0, 0, 0))[2]
        cr_off = bool(cr) and info.get(cr, (0, 0, 0))[2]
        if dr_off or cr_off or not dr or not cr:
            # one-sided and off-balance entries are not in the matrix
            for code, side in ((dr, 0), (cr, 1)):
                if code and info.get(code, (0, 0, 0))[2] and (not wanted or code in wanted):
                    off.setdefault(key(code), [0.0, 0.0])[side] += amount
            continue
        cell = matrix.setdefault(row_key(dr), {})
        cell[key(cr)] = cell.get(key(cr), 0.0) + amount
    return matrix, off, info


def account_title(code, info):
    name = (info.get(code) or (None, None))[1]
    return f"{code} {name}" if name else code


def get_columns(filters=None, matrix=None, off=None, info=None):
    """As in 1C: «Дебет» and the total take both rows of the header, the band «Кредит» stands over the codes of the
    credit accounts, the band «Позабалансові обороти» over «Дебет» | «Кредит»."""
    columns = [{"fieldname": "account_dr", "label": _("Debit"), "fieldtype": "Data", "width": 260}]
    credit = bands.side_label("cr")
    for code in sorted({cr for cells in (matrix or {}).values() for cr in cells}):
        columns.append(
            {"fieldname": f"cr:{code}", "label": code, "bo_band": credit, "fieldtype": "Currency", "precision": 2, "width": 120}
        )
    columns.append({"fieldname": "total", "label": _("Total (by Debit)"), "fieldtype": "Currency", "precision": 2, "width": 130})
    if int((filters or {}).get("off_balance") or 0):
        off_band = _(bands.OFF_BALANCE)
        for side in ("dr", "cr"):
            columns.append({"fieldname": f"off_{side}", "label": bands.side_label(side), "bo_band": off_band,
                            "fieldtype": "Currency", "precision": 2, "width": 130})
    return columns


def _regroup(data, levels, info, columns):
    """The debit rows under the levels the user chose: account, subaccount."""
    dimensions = {
        "account": (lambda row: _root(row["dr_code"], info), lambda row: account_title(_root(row["dr_code"], info), info)),
        "subaccount": (lambda row: row["dr_code"], lambda row: account_title(row["dr_code"], info)),
    }
    measures = dict.fromkeys([*columns, "total"], "sum")
    rows = structure.regroup(data, levels, dimensions, measures, label_field="account_dr")
    for row in rows:
        row.pop("diagonal", None)
    return rows


def get_rows(filters, matrix, off, info):
    data, totals, grand = [], {}, 0.0
    for dr in sorted(matrix):
        row = {"account_dr": account_title(dr, info), "dr_code": dr}
        for cr, amount in matrix[dr].items():
            row[f"cr:{cr}"] = amount
            totals[cr] = totals.get(cr, 0.0) + amount
        row["total"] = sum(matrix[dr].values())
        grand += row["total"]
        if dr in matrix[dr]:
            row["diagonal"] = f"cr:{dr}"  # Дт = Кт of the same account: grey
        data.append(row)
    if data and filters.get("_levels"):
        data = _regroup(data, filters._levels, info, [f"cr:{cr}" for cr in totals])
    if data:
        total = {"account_dr": _(TOTAL), "total": grand, "is_total": 1}
        total.update({f"cr:{cr}": amount for cr, amount in totals.items()})
        data.append(total)
    if int(filters.get("off_balance") or 0) and off:
        data.append({"account_dr": _(OFF_BALANCE_BLOCK), "is_group": 1})
        for code in sorted(off):
            data.append({"account_dr": account_title(code, info), "off_dr": off[code][0], "off_cr": off[code][1]})
    return data


def execute(filters=None):
    check_access()
    filters = prepare_filters(filters)
    allowed = organization_choices(filters.date_to)
    if not filters.organizations or not any(org in allowed for org in filters.organizations):
        return [], []
    validate_filters(filters)
    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    filters._levels = structure.chosen_levels(report, settings)
    matrix, off, info = build_matrix(filters, journal._organizations(filters))
    return structure.stack(
        get_columns(filters, matrix, off, info), get_rows(filters, matrix, off, info), report, settings, bold=False
    )


def get_report_structure(filters=None):
    """The tab «Структура»: the debit accounts by account and / or subaccount (default: the level of the parameters);
    the resource is the off-balance turnover, Dr over Cr."""
    filters = frappe._dict(filters or {})
    by_subaccount = filters.get("account_level") == LEVEL_SUBACCOUNT
    return structure.declare(
        [("account", "Account"), ("subaccount", "Subaccount")],
        ["subaccount"] if by_subaccount else ["account"],
        structure.side_resources((("off", bands.OFF_BALANCE),)),
    )


def header_text(filters):
    return _(HEADER).format(formatdate(filters.date_from, "dd.mm.yyyy"), formatdate(filters.date_to, "dd.mm.yyyy"))


@frappe.whitelist()
def get_header(filters=None):
    check_access()
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    return {"title": header_text(prepare_filters(filters))}


@frappe.whitelist()
def get_cell_filters(account_dr, account_cr, filters=None):
    """Drill-down of a cell: filters of the «Ledger Journal» with the pair and the period of the sheet."""
    check_access()
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    filters = prepare_filters(filters)
    return {
        "date_from": str(getdate(filters.date_from)),
        "date_to": str(getdate(filters.date_to)),
        "organizations": list(filters.organizations),
        "account_dr": [account_dr],
        "account_cr": [account_cr],
    }


def table_model(filters):
    """Table model of the platform (`frappe.beeone.report_export`); empty cells stay empty, the file is landscape."""
    check_access()
    filters = prepare_filters(filters)
    validate_filters(filters)
    matrix, off, info = build_matrix(filters, journal._organizations(filters))
    columns = bands.table_columns(
        get_columns(filters, matrix, off, info), lambda c: "text" if c["fieldname"] == "account_dr" else "money"
    )
    rows = []
    for row in get_rows(filters, matrix, off, info):
        kind = "total" if row.get("is_total") else "group" if row.get("is_group") else "item"
        rows.append({"kind": kind, "level": 0, "cells": {k: v for k, v in row.items() if v is not None}})
    return {"title": header_text(filters), "lines": [], "columns": columns, "rows": rows, "message": None}


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    table = table_model(filters)
    content = bands.to_file(table, file_type)
    frappe.response["filename"] = f"ledger_chess_sheet.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"
