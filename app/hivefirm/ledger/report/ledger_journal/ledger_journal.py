# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-010: report structure of the «Ledger Journal» (журнал проводок).

Parameters, defaults, limits and access (BUH-010); the entry selection and the columns (BUH-130).
The parameter behaviour belongs to BUH-132; BUH-131 adds the variants, the drill-down, the header and the Excel/PDF files.
"""

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.desk.search import get_link_title
from frappe.utils import add_days, add_months, flt, formatdate, get_first_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger
from hivefirm.ledger.report import structure

REPORT = "Ledger Journal"
ROLES = ("Бухгалтер", "Керівник", "Адміністратор")
DEFAULT_LIMIT = 5000

REGISTER = "Ledger Entry"
SLOTS = (1, 2, 3)
ENTRY_FIELDS = (
    "name", "registrar_type", "registrar", "line_no", "posting_date", "organization",
    "account_dr", "account_cr", "currency_dr", "currency_cr", "amount", "qty_dr", "qty_cr",
    "currency_amount_dr", "currency_amount_cr", "content", "rule_code",
    *(f"subconto_{side}_{i}" for side in ("dr", "cr") for i in SLOTS),
    *(f"subconto_{side}_doctype_{i}" for side in ("dr", "cr") for i in SLOTS),
)

TRUNCATED = "Показано перші {0} проводок; звузьте період або відбори"
TOTAL = "Разом"
HEADER = "Журнал проводок за {0} – {1}"

VARIANT_MAIN, VARIANT_BY_DOCUMENT, VARIANT_MANUAL = "main", "by_document", "manual"
VARIANTS = (VARIANT_MAIN, VARIANT_BY_DOCUMENT, VARIANT_MANUAL)

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCESS = "Немає доступу до звіту «Журнал проводок»"


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _main_organization():
    from hivefirm.company.settings import get_setting

    return _user_default("organization") or get_setting("default_organization")


def _allowed_organizations():
    """Organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def organization_choices(on_date=None):
    """Organizations with accounting on the date that the user may see."""
    names = organizations_with_ledger(on_date or today())
    allowed = _allowed_organizations()
    return [name for name in names if allowed is None or name in allowed]


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


@frappe.whitelist()
def registrar_type_query(doctype, txt, searchfield, start, page_len, filters):
    check_access()
    return [(name,) for name in registrar_type_choices() if name and txt.lower() in name.lower()]


def registrar_type_choices():
    """DocTypes that have entries in the register."""
    return frappe.get_all("Ledger Entry", pluck="registrar_type", distinct=True, order_by="registrar_type")


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    first = get_first_day(day)
    organization = _main_organization()
    return {
        "date_from": first,
        "date_to": add_days(add_months(first, 1), -1),
        "organizations": [organization] if organization else [],
        "account_dr": [],
        "account_cr": [],
        "registrar": None,
        "registrar_type": None,
        "rule_code": None,
        "manual_only": 0,
        "subconto_value": None,
        "limit": DEFAULT_LIMIT,
    }


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def validate_filters(filters):
    """Check the period order; a filled document makes the period irrelevant."""
    if not filters.get("registrar") and getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))


def get_columns(show_organization):
    columns = [
        {"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
        {"fieldname": "registrar", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "registrar_type", "width": 240},
        {"fieldname": "line_no", "label": _("No."), "fieldtype": "Int", "width": 50},
        {"fieldname": "account_dr", "label": _("Debit"), "fieldtype": "Data", "width": 80},
        {"fieldname": "subconto_dr", "label": _("Debit Subconto"), "fieldtype": "Data", "width": 220},
        {"fieldname": "account_cr", "label": _("Credit"), "fieldtype": "Data", "width": 80},
        {"fieldname": "subconto_cr", "label": _("Credit Subconto"), "fieldtype": "Data", "width": 220},
        {"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "qty_dr", "label": _("Debit Quantity"), "fieldtype": "Float", "precision": 3, "width": 100},
        {"fieldname": "qty_cr", "label": _("Credit Quantity"), "fieldtype": "Float", "precision": 3, "width": 100},
        {"fieldname": "currency_dr", "label": _("Debit Currency"), "fieldtype": "Data", "width": 80},
        {"fieldname": "currency_amount_dr", "label": _("Debit Currency Amount"), "fieldtype": "Float", "precision": 2, "width": 120},
        {"fieldname": "currency_cr", "label": _("Credit Currency"), "fieldtype": "Data", "width": 80},
        {"fieldname": "currency_amount_cr", "label": _("Credit Currency Amount"), "fieldtype": "Float", "precision": 2, "width": 120},
        {"fieldname": "content", "label": _("Content"), "fieldtype": "Data", "width": 220},
        {"fieldname": "rule_code", "label": _("Rule"), "fieldtype": "Data", "width": 80},
    ]
    if show_organization:
        columns.append({"fieldname": "organization", "label": _("Organization"), "fieldtype": "Data", "width": 160})
    return columns


def _as_list(value):
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def _with_subaccounts(accounts):
    children = {}
    for name, parent in frappe.get_all("Ledger Account", fields=["name", "parent_account"], as_list=True):
        if parent:
            children.setdefault(parent, []).append(name)
    result = []
    for account in _as_list(accounts):
        result.append(account)
        queue = [account]
        while queue:
            for child in children.get(queue.pop(0), []):
                if child not in result:
                    result.append(child)
                    queue.append(child)
    return list(dict.fromkeys(result))


def _subconto_text(row, side):
    parts = []
    for i in SLOTS:
        value = row.get(f"subconto_{side}_{i}")
        if not value:
            continue
        doctype = row.get(f"subconto_{side}_doctype_{i}")
        parts.append((get_link_title(doctype, value) if doctype else None) or value)
    return "; ".join(parts)


def _organizations(filters):
    organizations = _as_list(filters.organizations)
    allowed = _allowed_organizations()
    if allowed is not None:
        organizations = [name for name in organizations if name in allowed]
    return organizations


def read_entries(filters, organizations, limit):
    """Entries by the filters through the platform reader, ordered by date, document, line number."""
    src = aq.Source(REGISTER)
    where, params = [], []
    if not organizations:
        return [], False
    where.append(f"{src.m['organization']} IN ({', '.join(['%s'] * len(organizations))})")
    params.extend(organizations)
    if filters.get("registrar"):
        where.append("registrar = %s")
        params.append(filters.registrar)
    else:
        where.append(f"{src.date_field} >= %s AND {src.date_field} < %s")
        params.extend([getdate(filters.date_from), add_days(getdate(filters.date_to), 1)])
    if filters.get("registrar_type"):
        where.append("registrar_type = %s")
        params.append(filters.registrar_type)
    if filters.get("rule_code"):
        where.append("rule_code = %s")
        params.append(filters.rule_code)
    if int(filters.get("manual_only") or 0):
        where.append("is_manual = 1")
    for side in ("debit", "credit"):
        accounts = _with_subaccounts(filters.get("account_dr" if side == "debit" else "account_cr"))
        if accounts:
            cond = aq.acc_side_condition(REGISTER, [aq.Group(accounts)], sides=(side,))
            where.append(cond[0])
            params.extend(cond[1])
    if filters.get("subconto_value"):
        parts = []
        for side in ("debit", "credit"):
            cols = src.entry_cols(side)
            for slot in SLOTS:
                parts.append(f"{cols['slot'](slot)} = %s")
                params.append(filters.subconto_value)
        where.append(f"({' OR '.join(parts)})")
    columns = ", ".join(f"`{f}`" for f in ENTRY_FIELDS)
    rows = frappe.db.sql(
        f"SELECT {columns} FROM `tab{src.reg.register_doctype}` WHERE {' AND '.join(where)} "
        "ORDER BY posting_date ASC, registrar ASC, line_no ASC, name ASC LIMIT %s",
        [*params, limit + 1],
        as_dict=True,
    )
    return rows[:limit], len(rows) > limit


def _variant(filters):
    variant = filters.get("variant") or VARIANT_MAIN
    if variant not in VARIANTS:
        frappe.throw(_("Unknown report variant: {0}").format(variant))
    return variant


def header_text(filters):
    """«Журнал проводок за {період}»; a filled document makes the period irrelevant (all its entries are shown)."""
    return _(HEADER).format(formatdate(filters.date_from, "dd.mm.yyyy"), formatdate(filters.date_to, "dd.mm.yyyy"))


def filter_lines(filters):
    """Active filters as «label: value» lines under the header."""
    labels = (
        ("organizations", _("Organizations")), ("account_dr", _("Debit Account")), ("account_cr", _("Credit Account")),
        ("registrar_type", _("Document Type")), ("registrar", _("Document")), ("rule_code", _("Rule Code")),
        ("subconto_value", _("Subconto Value")),
    )
    lines = []
    for key, label in labels:
        value = filters.get(key)
        if value:
            lines.append(f"{label}: {', '.join(_as_list(value))}")
    if int(filters.get("manual_only") or 0):
        lines.append(_("Manual Only"))
    return lines


def account_card_filters(account, filters, organization=None):
    """Filters that open the «Ledger Account Card» of an account for the period of the journal."""
    organizations = _as_list(filters.get("organizations"))
    return {
        "account": account,
        "date_from": str(getdate(filters.get("date_from"))),
        "date_to": str(getdate(filters.get("date_to"))),
        "organization": organization or (organizations[0] if organizations else None),
    }


def _row_tone(row):
    return "negative" if flt(row.get("amount")) < 0 else None


def _document_rows(entries):
    """Group the entries by registrar: a group row with the sum of the document, then its entries."""
    data, groups = [], {}
    for out in entries:
        groups.setdefault((out.registrar_type, out.registrar), []).append(out)
    for (registrar_type, registrar), items in groups.items():
        amount = sum(flt(r.amount) for r in items)
        data.append(frappe._dict(
            registrar=registrar, registrar_type=registrar_type, posting_date=items[0].posting_date,
            amount=amount, indent=0, is_group=1, tone=_row_tone({"amount": amount}),
        ))
        for out in items:
            out.indent = 1
            data.append(out)
    return data


# the tab «Структура»: the levels above the entries (by date by default, by document in the variant «by document»)
DIMENSIONS = (
    ("day", "Date"),
    ("document", "Document"),
    ("account_dr", "Debit Account"),
    ("account_cr", "Credit Account"),
    ("organization", "Organization"),
)
RESOURCES = (
    ("qty", "Quantity", (("qty_dr", "Debit Quantity"), ("qty_cr", "Credit Quantity"))),
    ("currency_amount", "Currency Amount", (("currency_amount_dr", "Debit Currency Amount"), ("currency_amount_cr", "Credit Currency Amount"))),
)
MEASURES = dict.fromkeys(("amount", "qty_dr", "qty_cr"), "sum")


def get_report_structure(filters=None):
    """The tab «Структура»: the entries by date (by document in the variant «by document») or under the levels the
    user chooses; the quantity and the currency amount Dr over Cr."""
    by_document = (filters or {}).get("variant") == VARIANT_BY_DOCUMENT
    return structure.declare(DIMENSIONS, ["document"] if by_document else ["day"], RESOURCES)


def _regroup(entries, levels):
    """The entries under the levels the user chose, with the amount of every group."""
    dimensions = {
        "day": (lambda r: r.posting_date, lambda r: formatdate(r.posting_date, "dd.mm.yyyy")),
        "document": (lambda r: (r.registrar_type or "", r.registrar or ""), lambda r: r.registrar, lambda r: (str(r.posting_date), r.registrar or "")),
        "account_dr": (lambda r: r.account_dr or "", lambda r: r.account_dr or ""),
        "account_cr": (lambda r: r.account_cr or "", lambda r: r.account_cr or ""),
        "organization": (lambda r: r.organization or "", lambda r: r.organization or ""),
    }
    data = []
    for row in structure.regroup(entries, levels, dimensions, MEASURES, label_field="registrar", detail=True):
        row = frappe._dict(row)
        if row.get("is_group"):
            row.tone = _row_tone(row)
            if row.group_dimension != "document":
                row.pop("registrar_type", None)  # the label of the group is not a document
        data.append(row)
    return data


def get_data(filters, organizations):
    """Report rows of the chosen variant and the truncation flag."""
    variant = _variant(filters)
    if variant == VARIANT_MANUAL:
        filters.manual_only = 1
    rows, truncated = read_entries(filters, organizations, int(filters.limit))
    entries = []
    for row in rows:
        out = frappe._dict(row)
        out.subconto_dr = _subconto_text(row, "dr")
        out.subconto_cr = _subconto_text(row, "cr")
        out.tone = _row_tone(out)
        entries.append(out)
    if filters.get("_levels"):
        data = _regroup(entries, filters._levels)
    else:
        data = _document_rows(entries) if variant == VARIANT_BY_DOCUMENT else entries
    if entries:
        data.append({"registrar": _(TOTAL), "amount": sum(flt(r.amount) for r in entries), "tone": None})
    return data, truncated


def prepare(filters):
    check_access()
    filters = frappe._dict(filters or {})
    if isinstance(filters.get("organizations"), str) and filters.organizations.startswith("["):
        filters.organizations = frappe.parse_json(filters.organizations)
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    return filters


def apply_structure(filters):
    """The levels the user chose in the tab «Структура» (they replace the grouping of the variant) and the settings."""
    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    filters._levels = structure.chosen_levels(report, settings)
    return report, settings


def execute(filters=None):
    filters = prepare(filters)
    report, settings = apply_structure(filters)
    organizations = _organizations(filters)
    data, truncated = get_data(filters, organizations)
    message = _(TRUNCATED).format(int(filters.limit)) if truncated else None
    columns, data = structure.stack(get_columns(len(organizations) > 1), data, report, settings)
    return columns, data, message


KINDS = {"posting_date": "date", "amount": "money", "qty_dr": "qty", "qty_cr": "qty", "line_no": "text"}


def table_model(filters):
    """Table model of the platform (`frappe.beeone.report_export`): header, filter lines, columns, rows."""
    filters = prepare(filters)
    apply_structure(filters)
    organizations = _organizations(filters)
    data, truncated = get_data(filters, organizations)
    columns = [
        {"key": c["fieldname"], "label": c["label"], "kind": KINDS.get(c["fieldname"], "text")}
        for c in get_columns(len(organizations) > 1)
    ]
    rows = []
    for row in data:
        kind = "total" if row.get("registrar") == _(TOTAL) and not row.get("registrar_type") else (
            "group" if row.get("is_group") else "item"
        )
        cells = dict(row)
        if row.get("registrar_type") and row.get("registrar"):
            cells["registrar"] = f"{_(row.registrar_type)} {row.registrar}"
        rows.append({"kind": kind, "level": row.get("indent") or 0, "cells": cells})
    return {
        "title": header_text(filters),
        "lines": filter_lines(filters),
        "columns": columns,
        "rows": rows,
        "message": _(TRUNCATED).format(int(filters.limit)) if truncated else None,
    }


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the journal as the screen shows it (the first row is the header)."""
    from frappe.beeone import report_export as export

    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    table = table_model(filters)
    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"ledger_journal.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


@frappe.whitelist()
def get_header(filters=None):
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    filters = prepare(filters)
    return {"title": header_text(filters), "lines": filter_lines(filters)}


@frappe.whitelist()
def get_account_card_filters(account, filters=None, organization=None):
    check_access()
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    return account_card_filters(account, prepare(filters), organization)
