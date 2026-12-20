# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-012: report structure of the «Ledger Trial Balance» (ОСВ).

Parameters, defaults, period presets and access (BUH-012); the six sums per
balance account and the «Разом» row (BUH-139); the expanded balance, off-balance
accounts and the department filter (BUH-140); quantity and currency columns (BUH-141);
variants, drill-down, header, red marks, Excel/PDF files and the checks (BUH-142).
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, add_months, cint, flt, formatdate, get_first_day, get_last_day, getdate, today

from beeone_app.ledger import queries
from beeone_app.ledger.policy import organizations_with_ledger
from beeone_app.ledger.report import bands, structure

REPORT = "Ledger Trial Balance"

ROLES = ("Бухгалтер", "Керівник", "Адміністратор")
DETAIL_ACCOUNTS = "Рахунки"
DETAIL_SUBACCOUNTS = "Рахунки і субрахунки"
DETAIL_LEVELS = (DETAIL_ACCOUNTS, DETAIL_SUBACCOUNTS)
DEPARTMENT = "department"  # the Subconto Kind «Підрозділи»
TAX_KIND = "tax_kind"  # «Податки і збори»: 641/642 are expanded by the subaccount (the tax) and the tax kind
EXPANDED_KINDS = ("counterparty", "employee", TAX_KIND)  # «Контрагенти», «Працівники», «Податки і збори»

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCESS = "Немає доступу до звіту «Оборотно-сальдова відомість»"

VARIANT_MAIN = "ОСВ"
VARIANT_QTY_CURRENCY = "ОСВ з кількістю і валютами"
VARIANT_LEVEL_ONE = "ОСВ по рахунках першого рівня"
VARIANTS = (VARIANT_MAIN, VARIANT_QTY_CURRENCY, VARIANT_LEVEL_ONE)
VARIANT_PARAMS = {
    VARIANT_QTY_CURRENCY: {"with_quantity": 1, "by_currency": 1},
    VARIANT_LEVEL_ONE: {"detail_level": DETAIL_ACCOUNTS, "expanded_balance": 0},
}
HEADER = "Оборотно-сальдова відомість за {0} – {1}"
ORGANIZATIONS_LINE = "Організації: {0}"
GENERATED_LINE = "Дата формування: {0}"
OPPOSITE_HINT = "Сальдо протилежне виду рахунку"
UNBALANCED_HINT = "Порушено баланс: дебет не дорівнює кредиту"
INVALID_VARIANT = "Невідомий варіант звіту: {0}"


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _main_organization():
    from beeone_app.company.settings import get_setting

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
        "with_amount": 1,
        "by_currency": 0,
        "with_quantity": 0,
        "accounts": [],
        "hide_empty": 1,
        "department": None,
    }


def variant_values(variant):
    """Parameters a variant sets; the main variant is the defaults of the same parameters."""
    if variant in (None, "", VARIANT_MAIN):
        base = defaults()
        return {key: base[key] for key in ("detail_level", "expanded_balance", "off_balance", "with_amount", "by_currency", "with_quantity", "hide_empty")}
    if variant not in VARIANT_PARAMS:
        frappe.throw(_(INVALID_VARIANT).format(variant))
    return dict(VARIANT_PARAMS[variant])


@frappe.whitelist()
def get_variant_values(variant=None):
    check_access()
    return variant_values(variant)


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def validate_filters(filters):
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))


STAGES = bands.STAGE_RESOURCES


def get_report_structure(filters=None):
    """The tab «Структура»: accounts → subaccounts (the default follows «Detail Level»); the resources are the
    balances and the turnover, Dr over Cr (also of the quantity and the currency)."""
    detail = (filters or {}).get("detail_level") or DETAIL_SUBACCOUNTS
    resources = structure.side_resources(STAGES)
    for infix, label in (("qty", "Quantity"), ("cur", "Currency Amount")):
        resources += structure.side_resources(
            (f"{stage}_{infix}", f"{_(label)}: {_(title)}") for stage, title in STAGES
        )
    return structure.declare(
        [("account", "Account"), ("subaccount", "Subaccount")],
        ["account", "subaccount"] if detail == DETAIL_SUBACCOUNTS else ["account"],
        resources,
    )


def apply_structure(filters, settings, given):
    """The levels the user chose give the detail level (they replace the variant); a «Detail Level» changed from its
    default in the parameters stays. The accounts are always the outer level (the chart is a tree)."""
    levels = None if given else structure.chosen_levels(get_report_structure(filters), settings)
    if levels:
        filters.detail_level = DETAIL_SUBACCOUNTS if "subaccount" in levels else DETAIL_ACCOUNTS
    return filters


def _detail_given(filters):
    return filters.get("detail_level") not in (None, "", DETAIL_SUBACCOUNTS)


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    given = _detail_given(filters)
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    _apply_variant(filters)
    _check_indicators(filters)
    settings = structure.settings_of(REPORT)
    apply_structure(filters, settings, given)
    cols, rows = structure.stack(columns(filters), data(filters), get_report_structure(filters), settings, bold=False)
    return cols, rows, header_lines(filters)


def _apply_variant(filters):
    """The variants 2 and 3 set their parameters; the main variant keeps the parameters as the user set them."""
    variant = filters.get("variant")
    if variant in VARIANT_PARAMS:
        filters.update(variant_values(variant))
    elif variant not in (None, "", VARIANT_MAIN):
        frappe.throw(_(INVALID_VARIANT).format(variant))


def _check_indicators(filters):
    """«Сума», «Кількість» or «Валюта» is on (`structure.check_indicators`)."""
    structure.check_indicators(filters, cint(filters.get("with_quantity")), cint(filters.get("by_currency")))


def _prepared(filters):
    """Filters of a whitelisted call: parsed, with the defaults and the variant applied."""
    check_access()
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = frappe._dict(filters or {})
    if isinstance(filters.get("organizations"), str):
        filters.organizations = json.loads(filters.organizations) if filters.organizations.startswith("[") else [filters.organizations]
    given = _detail_given(filters)
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    _apply_variant(filters)
    apply_structure(filters, structure.settings_of(REPORT), given)
    return filters


def header_text(filters):
    return _(HEADER).format(formatdate(filters.date_from, "dd.mm.yyyy"), formatdate(filters.date_to, "dd.mm.yyyy"))


def header_lines(filters):
    """Lines above the report: the title with the period, the organizations, the date of generation."""
    return [
        header_text(filters),
        _(ORGANIZATIONS_LINE).format(", ".join(_organization_titles(filters.organizations))),
        _(GENERATED_LINE).format(formatdate(today(), "dd.mm.yyyy")),
    ]


def _organization_titles(organizations):
    """Names of the organizations as 1C shows them («ВІМАКС ПРО»), not their codes."""
    titles = dict(frappe.get_all("Organization", filters={"name": ["in", list(organizations)]}, fields=["name", "title"], as_list=True))
    return [titles.get(name) or name for name in organizations]


@frappe.whitelist()
def get_header(filters=None):
    lines = header_lines(_prepared(filters))
    return {"title": lines[0], "lines": lines[1:]}


@frappe.whitelist()
def drill_balance(filters, account):
    """Filters of «Ledger Account Trial Balance» for a balance cell: the same period and organizations, the account."""
    filters = _prepared(filters)
    return {
        "date_from": str(getdate(filters.date_from)),
        "date_to": str(getdate(filters.date_to)),
        "organizations": list(filters.organizations),
        "account": account,
    }


@frappe.whitelist()
def drill_turnover(filters, account, subconto_kind=None, subconto_value=None):
    """Filters of «Ledger Account Card» for a turnover cell; a subconto row of the expanded balance adds the subconto selection."""
    filters = _prepared(filters)
    result = {
        "date_from": str(getdate(filters.date_from)),
        "date_to": str(getdate(filters.date_to)),
        "organization": filters.organizations[0],
        "account": account,
        "side": "both",
    }
    if subconto_kind and subconto_value:
        result["subconto_filters"] = json.dumps({subconto_kind: subconto_value})
    return result


@frappe.whitelist()
def drill_menu(filters, account):
    """The menu of an account cell as in 1C: [{report, label, filters}] — ОСВ по рахунку, картка, аналіз, обороти по місяцях і по днях."""
    base = drill_balance(filters, account)
    period = {"date_from": base["date_from"], "date_to": base["date_to"]}
    many = {**period, "organizations": base["organizations"], "account": account}
    return [
        {"report": "Ledger Account Trial Balance", "label": _("ОСВ по рахунку {0}").format(account), "filters": many},
        {"report": "Ledger Account Card", "label": _("Картка рахунку {0}").format(account),
            "filters": {**period, "organization": base["organizations"][0], "account": account, "side": "both"}},
        {"report": "Ledger Account Analysis", "label": _("Аналіз рахунку {0}").format(account), "filters": many},
        {"report": "Ledger Account Turnover", "label": _("Обороти рахунку {0} по місяцях").format(account),
            "filters": {**many, "period_step": "Місяць"}},
        {"report": "Ledger Account Turnover", "label": _("Обороти рахунку {0} по днях").format(account),
            "filters": {**many, "period_step": "День"}},
    ]


def table_model(filters):
    """Table model of the platform (`frappe.beeone.report_export`); its files are landscape A4."""
    filters = _prepared(filters)
    _check_indicators(filters)
    rows = [
        {
            "kind": "total" if row.get("is_total") else ("group" if not row.get("indent") else "item"),
            "level": row.get("indent") or 0,
            "cells": dict(row),
            "format": {name: "negative" for name in row.get("red", [])},
        }
        for row in data(filters)
    ]
    return {
        "title": header_text(filters),
        "lines": header_lines(filters)[1:],
        "columns": bands.table_columns(
            columns(filters),
            lambda col: "text" if col["fieldname"] == "account" else ("qty" if "_qty_" in col["fieldname"] else "money"),
        ),
        "rows": rows,
        "message": None,
    }


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the trial balance as the screen shows it."""
    table = table_model(filters)
    content = bands.to_file(table, file_type)
    frappe.response["filename"] = f"ledger_trial_balance.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


def columns(filters=None):
    """As in 1C: «Рахунок» takes both rows of the header; the bands «Сальдо на початок періоду», «Обороти за період»,
    «Сальдо на кінець періоду» stand over «Дебет» | «Кредит» (`bands`), the quantity and the currency amount under
    the same bands as «Кількість Дт» | «Кількість Кт». «Сума» off: no amount columns (the quantity and the currency
    amount stay under the bands)."""
    result = [{"fieldname": "account", "label": _("Account"), "fieldtype": "Data", "width": 320}]
    if structure.with_amount(filters):
        result += bands.side_columns(lambda stage, side: f"{stage}_{side}")
    if filters and filters.get("with_quantity"):
        result += _six("qty", "Float", 3)
    if filters and filters.get("by_currency"):
        result += _six("cur", "Currency", 2)
    return result


def _six(infix, fieldtype, precision):
    return bands.side_columns(lambda stage, side: f"{stage}_{infix}_{side}", infix, fieldtype, precision, 120)


def _accounts(off_balance=0):
    """Accounts of one block by code: {code: {parent, title, kind, quantity, currency, subconto}}; subconto is the kinds in slot order."""
    rows = frappe.get_all(
        "Ledger Account",
        filters={"off_balance": off_balance},
        fields=["name", "parent_account", "display_title", "account_kind", "quantity_accounting", "currency_accounting"],
    )
    kinds = {}
    for row in frappe.get_all(
        "Ledger Account Subconto",
        filters={"parenttype": "Ledger Account", "parent": ["in", [row.name for row in rows]]},
        fields=["parent", "subconto_kind"],
        order_by="idx",
    ):
        kinds.setdefault(row.parent, []).append(row.subconto_kind)
    return {
        row.name: {
            "parent": row.parent_account,
            "title": row.display_title or row.name,
            "kind": row.account_kind,
            "quantity": int(row.quantity_accounting or 0),
            "currency": int(row.currency_accounting or 0),
            "subconto": kinds.get(row.name, []),
        }
        for row in rows
    }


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


def _department_slots(accounts):
    """{slot: [codes]}: the 0-based subconto slot of «Підрозділи» for the accounts that have the subconto."""
    slots = {}
    for code, info in accounts.items():
        if DEPARTMENT in info["subconto"]:
            slots.setdefault(info["subconto"].index(DEPARTMENT), []).append(code)
    return slots


def _sums(filters, accounts):
    """Signed sums per account (own postings only): {code: [opening, turnover_dr, turnover_cr]}."""
    sums = {}
    opening_day = add_days(getdate(filters.date_from), -1)
    if filters.department:
        # only the postings with the department in the «Підрозділи» slot; accounts without the subconto drop out
        reads = [(codes, (slot + 1,)) for slot, codes in _department_slots(accounts).items()]
    else:
        reads = [(list(accounts), ())]
    for codes, levels in reads:
        for organization in filters.organizations:
            for row in queries.balance(organization, codes, opening_day, levels):
                if levels and row["levels"][0] != filters.department:
                    continue
                sums.setdefault(row["account"], [0.0, 0.0, 0.0])[0] += flt(row["amount"])
            for row in queries.turnover(organization, codes, filters.date_from, filters.date_to, levels):
                if levels and row["levels"][0] != filters.department:
                    continue
                vec = sums.setdefault(row["account"], [0.0, 0.0, 0.0])
                vec[1] += flt(row["debit"])
                vec[2] += flt(row["credit"])
    return sums


def _expanded_codes(accounts):
    """Active-passive accounts whose first subconto is «Контрагенти», «Працівники» or «Податки і збори»."""
    return [
        code
        for code, info in accounts.items()
        if info["kind"] == "active_passive" and info["subconto"][:1] and info["subconto"][0] in EXPANDED_KINDS
    ]


def _expansion(filters, accounts, on_date):
    """{code: extra}: what the expanded balance adds to BOTH columns of the account (or group) on the date.

    The balance by the values of the first subconto: Σ debit balances and Σ credit balances; against the
    collapsed balance both columns grow by the same extra, so Σ Дт = Σ Кт holds. A group is expanded over
    ALL its subaccounts (361 + 362 by the counterparty, as in 1C), so every ancestor gets its own extra:
    the extras of the subaccounts are not added up. The tax accounts (641/642) are expanded by the
    subaccount and the tax kind: the subaccount is part of the key (the taxes are not netted against each other).
    """
    codes = _expanded_codes(accounts)
    if not codes:
        return {}
    by_value = {}
    for organization in filters.organizations:
        for row in queries.entry_balances(organization, codes, on_date):
            if filters.department:
                slots = [i for i, kind in enumerate(row["types"]) if kind == DEPARTMENT]
                if not slots or row["subs"][slots[0]] != filters.department:
                    continue
            leaf = row["account"]
            value = (leaf, row["subs"][0]) if accounts[leaf]["subconto"][0] == TAX_KIND else row["subs"][0]
            for code in _ancestors(accounts, leaf):
                key = (code, value)
                by_value[key] = by_value.get(key, 0.0) + flt(row["amount"])
    # the groups with an expanded subaccount also hold the subaccounts that are not expanded (371 active, 681 passive,
    # 6431/6432/6441/6442): each of them is one more item of the group, keyed by the subaccount, so that it is not netted
    # against its neighbours (371 Дт + 377 Кт → 37 shows both sides, as the Ф1 lines do)
    groups = {ancestor for code in codes for ancestor in _ancestors(accounts, code)[1:]}
    plain = [code for code in accounts if code not in codes and set(_ancestors(accounts, code)[1:]) & groups]
    for leaf, amount in _plain_balances(filters, accounts, plain, on_date).items():
        for code in _ancestors(accounts, leaf)[1:]:
            if code in groups:
                by_value[(code, (leaf, None))] = by_value.get((code, (leaf, None)), 0.0) + amount
    totals = {}
    for (code, _value), amount in by_value.items():
        vec = totals.setdefault(code, [0.0, 0.0])  # Σ debit balances, Σ credit balances
        debit, credit = _side(amount)
        vec[0] += debit
        vec[1] += credit
    return {code: flt(min(debit, credit), 2) for code, (debit, credit) in totals.items()}


def _plain_balances(filters, accounts, codes, on_date):
    """{code: signed balance on the date} of the accounts, as _sums reads them (the department filter keeps only the accounts with it)."""
    if not codes:
        return {}
    if filters.department:
        slots = _department_slots(accounts)
        reads = [([c for c in group if c in codes], (slot + 1,)) for slot, group in slots.items()]
    else:
        reads = [(codes, ())]
    result = {}
    for read_codes, levels in reads:
        if not read_codes:
            continue
        for organization in filters.organizations:
            for row in queries.balance(organization, read_codes, on_date, levels):
                if levels and row["levels"][0] != filters.department:
                    continue
                result[row["account"]] = result.get(row["account"], 0.0) + flt(row["amount"])
    return result


def _rolled_up(accounts, sums, extras):
    """Every account carries the sums of its own postings and of all its subaccounts.

    The vector is [opening, turnover_dr, turnover_cr, opening extra, closing extra]; the extras are per account.
    """
    rolled = {}
    for code, vec in sums.items():
        if code not in accounts:
            continue
        for ancestor in _ancestors(accounts, code):
            target = rolled.setdefault(ancestor, [0.0] * 5)
            for i, value in enumerate(vec):
                target[i] += value
    for code, (opening, closing) in extras.items():
        # the extra of an account is already computed over all its subaccounts (_expansion): set, do not roll up
        if code in accounts:
            rolled.setdefault(code, [0.0] * 5)[3:] = [opening, closing]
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


def _detail_sums(filters, accounts):
    """Quantity and currency sums per account (own postings only), by the same reads as _sums.

    Returns ({code: [opening, debit, credit]}, {code: {currency: [opening, debit, credit]}}); the currency
    rows only for the accounts that keep currency records (and only when «by_currency» is on).
    """
    qty, cur = {}, {}
    if not (filters.with_quantity or filters.by_currency):
        return qty, cur
    opening_day = add_days(getdate(filters.date_from), -1)
    if filters.department:
        reads = [(codes, (slot + 1,)) for slot, codes in _department_slots(accounts).items()]
    else:
        reads = [(list(accounts), ())]
    by_currency = bool(filters.by_currency)
    for codes, levels in reads:
        groups = [aq.Group(codes, level_slots=[level - 1 for level in levels])]
        for organization in filters.organizations:
            opening = aq.acc_balance(
                queries.REGISTER, opening_day, groups, organizations=[organization],
                by_currency=by_currency, n_levels=len(levels),
            )
            turnover = aq.acc_turnover(
                queries.REGISTER, getdate(filters.date_from), add_days(getdate(filters.date_to), 1), groups,
                organizations=[organization], by_currency=by_currency, n_levels=len(levels),
            )
            for (code, lvl, currency), values in opening.items():
                if levels and lvl[0] != filters.department:
                    continue
                _add_detail(qty, cur, accounts, code, currency, 0, flt(values["quantity"]), flt(values["currency_amount"]))
            for (code, lvl, currency), vec in turnover.items():
                if levels and lvl[0] != filters.department:
                    continue
                _add_detail(qty, cur, accounts, code, currency, 1, flt(vec[2]), flt(vec[4]))
                _add_detail(qty, cur, accounts, code, currency, 2, flt(vec[3]), flt(vec[5]))
    return qty, cur


def _add_detail(qty, cur, accounts, code, currency, slot, quantity, amount):
    qty.setdefault(code, [0.0, 0.0, 0.0])[slot] += quantity
    if currency and accounts[code]["currency"]:
        cur.setdefault(code, {}).setdefault(currency, [0.0, 0.0, 0.0])[slot] += amount


def _roll_detail(accounts, own):
    """Add every account's vectors to all its ancestors: the same roll-up as the amounts."""
    rolled = {}
    for code, vec in own.items():
        if code not in accounts:
            continue
        for ancestor in _ancestors(accounts, code):
            target = rolled.setdefault(ancestor, [0.0, 0.0, 0.0])
            for i, value in enumerate(vec):
                target[i] += value
    return rolled


def _roll_currencies(accounts, own):
    rolled = {}
    for code, by_cur in own.items():
        if code not in accounts:
            continue
        for ancestor in _ancestors(accounts, code):
            for currency, vec in by_cur.items():
                target = rolled.setdefault(ancestor, {}).setdefault(currency, [0.0, 0.0, 0.0])
                for i, value in enumerate(vec):
                    target[i] += value
    return rolled


def _keeps(accounts, code, key):
    """The account or one of its subaccounts keeps quantity/currency records."""
    return any(info[key] and code in _ancestors(accounts, other) for other, info in accounts.items())


def _six_values(infix, vec, digits):
    """The six columns of a [opening, debit, credit] vector (signed balances split into Дт/Кт)."""
    opening, dr, cr = vec
    closing = opening + dr - cr
    values = {}
    for stage, balance in (("opening", opening), ("closing", closing)):
        balance = flt(balance, digits)
        values[f"{stage}_{infix}_dr"] = balance if balance > 0 else 0.0
        values[f"{stage}_{infix}_cr"] = -balance if balance < 0 else 0.0
    values[f"turnover_{infix}_dr"] = flt(dr, digits)
    values[f"turnover_{infix}_cr"] = flt(cr, digits)
    return values


def _opposite_columns(kind, row):
    """Columns whose balance is opposite to the kind of the account: active with Кт, passive with Дт."""
    side = {"active": "cr", "passive": "dr"}.get(kind)
    if not side:
        return []
    return [f"{stage}_{side}" for stage in ("opening", "closing") if row[f"{stage}_{side}"]]


def _row(label, indent, opening, dr, cr, opening_extra=0.0, closing_extra=0.0):
    closing = opening + dr - cr
    opening_dr, opening_cr = _side(opening)
    closing_dr, closing_cr = _side(closing)
    return {
        "account": label,
        "indent": indent,
        "opening_dr": flt(opening_dr + opening_extra, 2),
        "opening_cr": flt(opening_cr + opening_extra, 2),
        "turnover_dr": flt(dr, 2),
        "turnover_cr": flt(cr, 2),
        "closing_dr": flt(closing_dr + closing_extra, 2),
        "closing_cr": flt(closing_cr + closing_extra, 2),
    }


def _block(filters, total_label, off_balance):
    """Rows of the accounts of one block (balance or off-balance) and its total row."""
    accounts = _accounts(off_balance)
    tree = _children(accounts)
    keep, roots = _selected(accounts, tree, filters)
    extras = {}
    if filters.expanded_balance:
        opening = _expansion(filters, accounts, add_days(getdate(filters.date_from), -1))
        closing = _expansion(filters, accounts, filters.date_to)
        extras = {code: (opening.get(code, 0.0), closing.get(code, 0.0)) for code in set(opening) | set(closing)}
    rolled = _rolled_up(accounts, _sums(filters, accounts), extras)
    qty_own, cur_own = _detail_sums(filters, accounts)
    qty_rolled, cur_rolled = _roll_detail(accounts, qty_own), _roll_currencies(accounts, cur_own)
    with_subaccounts = filters.detail_level == DETAIL_SUBACCOUNTS
    rows = []
    total = [0.0] * 5

    def has_data(code, row):
        """«Лише з даними»: a row of the indicators shown has a value (only the amount when it is shown, as before)."""
        if structure.with_amount(filters):
            return any(row[k] for k in SUM_FIELDS)
        quantity = filters.with_quantity and _keeps(accounts, code, "quantity") and any(qty_rolled.get(code) or ())
        return bool(quantity or any(any(vec) for vec in (cur_rolled.get(code) or {}).values()))

    def add(code, indent):
        row = _row(accounts[code]["title"], indent, *rolled.get(code, [0.0] * 5))
        row["account_code"] = code
        if not indent:
            row["bold"] = 1  # first-level accounts in bold, subaccounts are indented
        red = _opposite_columns(accounts[code]["kind"], row)
        if red:
            row["red"] = red
            row["hint"] = _(OPPOSITE_HINT)
        if not (filters.hide_empty and not has_data(code, row)):
            if filters.with_quantity and _keeps(accounts, code, "quantity"):
                row.update(_six_values("qty", qty_rolled.get(code, [0.0] * 3), 3))
            rows.append(row)
            for currency in sorted(cur_rolled.get(code, {})):
                currency_row = {"account": currency, "indent": indent + 1}
                currency_row.update(_six_values("cur", cur_rolled[code][currency], 2))
                if any(currency_row[k] for k in currency_row if k.endswith(("_dr", "_cr"))) or not filters.hide_empty:
                    rows.append(currency_row)
        if with_subaccounts:
            for child in tree.get(code, []):
                if child in keep:
                    add(child, indent + 1)

    for root in roots:
        add(root, 0)
        for i, value in enumerate(rolled.get(root, [0.0] * 5)):
            total[i] += value  # first level only: subaccounts are inside their parents
    if rows:
        total_row = {**_row(total_label, 0, *total), "bold": 1, "is_total": 1}
        first_level = [r for r in rows if not r.get("indent") and r.get("account_code")]
        for column in ("opening_dr", "opening_cr", "closing_dr", "closing_cr"):
            # docs/бухоблік/звіт-осв.md: the total is the sum of the first-level rows in each of the columns (not the net of the signed balances)
            total_row[column] = flt(sum(r[column] for r in first_level), 2)
        if any(flt(total_row[f"{stage}_dr"], 2) != flt(total_row[f"{stage}_cr"], 2) for stage in ("opening", "turnover", "closing")):
            total_row["unbalanced"] = 1
            total_row["hint"] = _(UNBALANCED_HINT)
        rows.append(total_row)
    return rows


def data(filters):
    rows = _block(filters, _("Balance Total"), 0)
    if filters.off_balance:
        rows += _block(filters, _("Off-Balance Total"), 1)
    return rows


SUM_FIELDS = ("opening_dr", "opening_cr", "turnover_dr", "turnover_cr", "closing_dr", "closing_cr")
