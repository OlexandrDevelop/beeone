# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-010: report structure of the «Ledger Journal» (журнал проводок).

Parameters, defaults, limits and access (BUH-010); the entry selection and the columns (BUH-130).
The parameter behaviour belongs to BUH-132 and the variants/drill-down to BUH-131.
"""

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.desk.search import get_link_title
from frappe.utils import add_days, add_months, flt, get_first_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger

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


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    organizations = _organizations(filters)
    limit = int(filters.limit)
    rows, truncated = read_entries(filters, organizations, limit)
    data = []
    for row in rows:
        out = frappe._dict(row)
        out.subconto_dr = _subconto_text(row, "dr")
        out.subconto_cr = _subconto_text(row, "cr")
        data.append(out)
    if data:
        data.append({"registrar": _(TOTAL), "amount": sum(flt(r.amount) for r in data)})
    message = _(TRUNCATED).format(limit) if truncated else None
    return get_columns(len(organizations) > 1), data, message
