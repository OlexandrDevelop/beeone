# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-012: report structure of the «Ledger Trial Balance» (ОСВ).

Parameters, defaults, period presets and access (BUH-012); the six sums per
balance account and the «Разом» row (BUH-139). The expanded balance, off-balance
accounts, currency and quantity belong to BUH-140…142.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, flt, get_first_day, get_last_day, getdate, today

from hivefirm.ledger import queries
from hivefirm.ledger.policy import organizations_with_ledger

ROLES = ("Бухгалтер", "Керівник", "Адміністратор")
DETAIL_ACCOUNTS = "Рахунки"
DETAIL_SUBACCOUNTS = "Рахунки і субрахунки"
DETAIL_LEVELS = (DETAIL_ACCOUNTS, DETAIL_SUBACCOUNTS)

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCESS = "Немає доступу до звіту «Оборотно-сальдова відомість»"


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
def department_query(doctype, txt, searchfield, start, page_len, filters):
    """Business Units of the type «Підрозділ» for the subconto filter."""
    check_access()
    return frappe.get_all(
        "Business Unit",
        filters={"unit_type": "department", "name": ["like", f"%{txt}%"]},
        as_list=True,
        limit_start=start,
        limit_page_length=page_len,
    )


def period_presets(on_date=None):
    """Quick period choices on the date: month, quarter, year, year to date."""
    day = getdate(on_date or today())
    quarter_first = day.replace(month=3 * ((day.month - 1) // 3) + 1, day=1)
    year_first = day.replace(month=1, day=1)
    return {
        "month": (get_first_day(day), get_last_day(day)),
        "quarter": (quarter_first, add_days(add_months(quarter_first, 3), -1)),
        "year": (year_first, day.replace(month=12, day=31)),
        "year_to_date": (year_first, day),
    }


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    first, last = period_presets(on_date)["month"]
    organization = _main_organization()
    return {
        "date_from": first,
        "date_to": last,
        "organizations": [organization] if organization else [],
        "detail_level": DETAIL_SUBACCOUNTS,
        "expanded_balance": 1,
        "off_balance": 0,
        "by_currency": 0,
        "with_quantity": 0,
        "accounts": [],
        "hide_empty": 1,
        "department": None,
    }


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def validate_filters(filters):
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    return columns(), data(filters)


def columns():
    result = [{"fieldname": "account", "label": _("Account"), "fieldtype": "Data", "width": 320}]
    for fieldname, label in (
        ("opening_dr", "Opening Balance, Dr"),
        ("opening_cr", "Opening Balance, Cr"),
        ("turnover_dr", "Turnover, Dr"),
        ("turnover_cr", "Turnover, Cr"),
        ("closing_dr", "Closing Balance, Dr"),
        ("closing_cr", "Closing Balance, Cr"),
    ):
        result.append({"fieldname": fieldname, "label": _(label), "fieldtype": "Currency", "precision": 2, "width": 140})
    return result


def _accounts():
    """Balance sheet accounts by code: {code: {parent, title}}; off-balance accounts are BUH-141."""
    rows = frappe.get_all(
        "Ledger Account",
        filters={"off_balance": 0},
        fields=["name", "parent_account", "display_title"],
    )
    return {row.name: {"parent": row.parent_account, "title": row.display_title or row.name} for row in rows}


def _children(accounts):
    tree = {}
    for code, info in accounts.items():
        parent = info["parent"] if info["parent"] in accounts else None
        tree.setdefault(parent, []).append(code)
    for codes in tree.values():
        codes.sort()  # the code as a string
    return tree


def _ancestors(accounts, code):
    chain = [code]
    while accounts[chain[-1]]["parent"] in accounts:
        chain.append(accounts[chain[-1]]["parent"])
    return chain


def _sums(filters, accounts):
    """Signed sums per account (own postings only): {code: [opening, turnover_dr, turnover_cr]}."""
    codes = list(accounts)
    sums = {}
    opening_day = add_days(getdate(filters.date_from), -1)
    for organization in filters.organizations:
        for row in queries.balance(organization, codes, opening_day):
            sums.setdefault(row["account"], [0.0, 0.0, 0.0])[0] += flt(row["amount"])
        for row in queries.turnover(organization, codes, filters.date_from, filters.date_to):
            vec = sums.setdefault(row["account"], [0.0, 0.0, 0.0])
            vec[1] += flt(row["debit"])
            vec[2] += flt(row["credit"])
    return sums


def _rolled_up(accounts, sums):
    """Every account carries the sums of its own postings and of all its subaccounts."""
    rolled = {}
    for code, vec in sums.items():
        if code not in accounts:
            continue
        for ancestor in _ancestors(accounts, code):
            target = rolled.setdefault(ancestor, [0.0, 0.0, 0.0])
            for i, value in enumerate(vec):
                target[i] += value
    return rolled


def _selected(accounts, tree, filters):
    """Codes of the report: the selected accounts with all their subaccounts (all accounts when none)."""
    if not filters.accounts:
        return set(accounts), tree.get(None, [])
    chosen = {code for code in filters.accounts if code in accounts}
    keep = set()
    stack = list(chosen)
    while stack:
        code = stack.pop()
        keep.add(code)
        stack.extend(tree.get(code, []))
    roots = sorted(code for code in chosen if not set(_ancestors(accounts, code)[1:]) & chosen)
    return keep, roots


def _side(value):
    """(debit, credit) of a signed balance."""
    value = flt(value, 2)
    return (value, 0.0) if value > 0 else (0.0, -value)


def _row(label, indent, opening, dr, cr):
    closing = opening + dr - cr
    opening_dr, opening_cr = _side(opening)
    closing_dr, closing_cr = _side(closing)
    return {
        "account": label,
        "indent": indent,
        "opening_dr": opening_dr,
        "opening_cr": opening_cr,
        "turnover_dr": flt(dr, 2),
        "turnover_cr": flt(cr, 2),
        "closing_dr": closing_dr,
        "closing_cr": closing_cr,
    }


def data(filters):
    accounts = _accounts()
    tree = _children(accounts)
    keep, roots = _selected(accounts, tree, filters)
    rolled = _rolled_up(accounts, _sums(filters, accounts))
    with_subaccounts = filters.detail_level == DETAIL_SUBACCOUNTS
    rows = []
    total = [0.0, 0.0, 0.0]

    def add(code, indent):
        vec = rolled.get(code, [0.0, 0.0, 0.0])
        row = _row(accounts[code]["title"], indent, *vec)
        if not (filters.hide_empty and not any(row[k] for k in SUM_FIELDS)):
            rows.append(row)
        if with_subaccounts:
            for child in tree.get(code, []):
                if child in keep:
                    add(child, indent + 1)

    for root in roots:
        add(root, 0)
        for i, value in enumerate(rolled.get(root, [0.0, 0.0, 0.0])):
            total[i] += value  # first level only: subaccounts are inside their parents
    if rows:
        rows.append({**_row(_("Balance Total"), 0, *total), "bold": 1})
    return rows


SUM_FIELDS = ("opening_dr", "opening_cr", "turnover_dr", "turnover_cr", "closing_dr", "closing_cr")
