# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-245: Script Report «Ledger Subconto Trial Balance» (ОСВ по субконто): parameters, defaults, checks and access.

Source of truth: docs/бухоблік/звіт-осв-по-субконто.md. BUH-246 is the calculation, the columns, the variants, the header.
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, formatdate, get_first_day, get_last_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger
from hivefirm.ledger.queries import MAX_LEVELS as MAX_SLOTS, REGISTER
from hivefirm.ledger.report import structure
from hivefirm.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as osv

REPORT = "Ledger Subconto Trial Balance"
ROLES = ("Бухгалтер", "Головний бухгалтер", "Керівник", "Адміністратор")
MIN_LEVELS = 1
MAX_LEVELS = 3

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
LEVELS_COUNT = "Вкажіть від 1 до 3 видів субконто"
NO_ORGANIZATION = "Не вказано організації"
NO_LEDGER = "Організація {0} не веде бухгалтерський облік або недоступна"
ACCOUNT_WITHOUT_KINDS = "Рахунок {0} не має всіх вибраних видів субконто"
ACCOUNTS_REMOVED = "З відбору вилучено рахунки без вибраних видів субконто: {0}"
HEADER = "ОСВ по субконто {0} за {1} – {2}"
NO_VARIANT = "Невідомий варіант звіту «{0}»"
VARIANT_COUNTERPARTIES = "Розрахунки з контрагентами"
VARIANT_STOCK = "Запаси за складами"
VARIANT_EXPENSES = "Витрати за статтями"
# variant -> (levels, account code prefixes or None for any account, with quantity)
VARIANTS = {
    VARIANT_COUNTERPARTIES: (["counterparty", "contract"], ("36", "37", "63", "68"), 0),
    VARIANT_STOCK: (["warehouse", "item"], None, 1),
    VARIANT_EXPENSES: (["income_expense_item", "department"], None, 0),
}
MEASURES = (("", 2), ("_qty", 3), ("_cur", 2))  # column suffix, precision; in the order of the vectors
NO_ACCESS = "Немає доступу до звіту «ОСВ по субконто»"


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def organization_choices(on_date=None):
    """Organizations with accounting on the date that the user may see (as in BUH-012)."""
    return osv.organization_choices(on_date)


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


def as_list(value):
    """A multi-select value (list, JSON text or comma-separated text) as a list of strings."""
    return osv._as_list(value)


def account_kinds(account):
    """Subconto kinds of the account."""
    return frappe.get_all(
        "Ledger Account Subconto",
        filters={"parent": account, "parenttype": "Ledger Account"},
        pluck="subconto_kind",
        order_by="idx asc",
    )


def accounts_with_kinds(kinds, accounts=None):
    """Accounts (of ``accounts`` or all) that have every kind of ``kinds``."""
    kinds = list(kinds or [])
    if not kinds:
        return []
    if accounts is None:
        accounts = frappe.get_all("Ledger Account", pluck="name", order_by="name")
    return [account for account in accounts if set(kinds) <= set(account_kinds(account))]


def narrow_accounts(levels, accounts=None):
    """(accounts that have all the chosen kinds, accounts removed from the selection)."""
    kept = accounts_with_kinds(levels, accounts)
    removed = [account for account in (accounts or []) if account not in kept]
    return kept, removed


@frappe.whitelist()
def get_account_choices(levels=None, txt=""):
    """Accounts the user may choose: those that have all the chosen kinds of subconto."""
    check_access()
    kinds = as_list(levels)
    if not kinds:
        return []
    return [
        {"value": name, "description": ""}
        for name in accounts_with_kinds(kinds)
        if (txt or "").lower() in name.lower()
    ]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = osv._main_organization()
    return {
        "date_from": get_first_day(day),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "levels": [],
        "accounts": [],
        "subconto_filters": None,
        "with_accounts": 0,
        "currency": None,
        "with_quantity": 0,
    }


def prepare_filters(filters):
    """Filters with the defaults and the lists normalised."""
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    for key in ("organizations", "levels", "accounts"):
        filters[key] = as_list(filters.get(key))
    return filters


def validate_filters(filters):
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if not MIN_LEVELS <= len(filters.levels) <= MAX_LEVELS or len(set(filters.levels)) != len(filters.levels):
        frappe.throw(_(LEVELS_COUNT))
    if not filters.organizations:
        frappe.throw(_(NO_ORGANIZATION))
    allowed = set(organization_choices(filters.date_to))
    for organization in filters.organizations:
        if organization not in allowed:
            frappe.throw(_(NO_LEDGER).format(organization))
    for account in filters.accounts:
        if not set(filters.levels) <= set(account_kinds(account)):
            frappe.throw(_(ACCOUNT_WITHOUT_KINDS).format(account))


def apply_variant(filters):
    """Set the levels, the accounts and the quantity of the chosen variant (no variant: the parameters stay)."""
    variant = filters.get("variant")
    if not variant:
        return
    if variant not in VARIANTS:
        frappe.throw(_(NO_VARIANT).format(variant))
    levels, prefixes, with_quantity = VARIANTS[variant]
    filters.levels = list(levels)
    if with_quantity:
        filters.with_quantity = 1
    filters.account_prefixes = list(prefixes or ())


def get_report_structure(filters=None):
    """The tab «Структура»: the subconto kinds of the levels (by default those of the parameters or of the variant);
    the resources are the balances and the turnover, Dr over Cr (also of the quantity and the currency)."""
    filters = frappe._dict(filters or {})
    default = as_list(filters.get("levels")) or list(VARIANTS.get(filters.get("variant"), ([],))[0])
    keys = ("opening", "Opening Balance"), ("turnover", "Turnover"), ("closing", "Closing Balance")
    resources = structure.side_resources(keys)
    for suffix, label in (("qty", "Quantity"), ("cur", "Currency Amount")):
        resources += structure.side_resources((f"{key}_{suffix}", f"{_(label)} {_(key_label)}") for key, key_label in keys)
    dimensions = structure.subconto_dimensions()
    return structure.declare(dimensions, default or [key for key, _label in dimensions][:1], resources, MAX_LEVELS)


def execute(filters=None):
    check_access()
    filters = prepare_filters(filters)
    given = bool(filters.levels)
    apply_variant(filters)
    settings = structure.settings_of(REPORT)
    report = get_report_structure(filters)
    # the levels the user chose replace those of the variant; the levels of the parameters stay
    levels = None if given else structure.chosen_levels(report, settings)
    if levels:
        filters.levels = levels
        filters._structured = 1
    validate_filters(filters)
    columns, data = structure.stack(get_columns(filters), get_data(filters), report, settings)
    return columns, data, get_header(filters)


def get_header(filters):
    """Title above the report: «ОСВ по субконто {kinds} за {period}»."""
    filters = prepare_filters(filters)
    if not filters.get("_structured"):
        apply_variant(filters)
    kinds = ", ".join(
        frappe.db.get_value("Subconto Kind", kind, "kind_name") or kind for kind in as_list(filters.levels)
    )
    return [
        _(HEADER).format(kinds, formatdate(filters.date_from, "dd.mm.yyyy"), formatdate(filters.date_to, "dd.mm.yyyy")),
        "{0}: {1}".format(_("Organizations"), ", ".join(as_list(filters.organizations))),
    ]


def _with_quantity(filters):
    return bool(int(filters.get("with_quantity") or 0))


def get_columns(filters=None):
    filters = frappe._dict(filters or {})
    columns = [{"fieldname": "group_value", "label": _("Subconto"), "fieldtype": "Data", "width": 320}]
    for key, label in (("opening", "Opening Balance"), ("turnover", "Turnover"), ("closing", "Closing Balance")):
        for side, side_label in (("dr", "Dr"), ("cr", "Cr")):
            columns.append(
                {
                    "fieldname": f"{key}_{side}",
                    "label": _("{0} {1}").format(_(label), _(side_label)),
                    "fieldtype": "Currency",
                    "precision": 2,
                    "width": 140,
                }
            )
    extra = []
    if _with_quantity(filters):
        extra.append(("qty", "Quantity", "Float", 3))
    if filters.get("currency"):
        extra.append(("cur", "Currency Amount", "Currency", 2))
    for suffix, label, fieldtype, precision in extra:
        for key, key_label in (("opening", "Opening Balance"), ("turnover", "Turnover"), ("closing", "Closing Balance")):
            for side, side_label in (("dr", "Dr"), ("cr", "Cr")):
                columns.append(
                    {
                        "fieldname": f"{key}_{suffix}_{side}",
                        "label": _("{0} {1} {2}").format(_(label), _(key_label), _(side_label)),
                        "fieldtype": fieldtype,
                        "precision": precision,
                        "width": 130,
                    }
                )
    return columns


def _split(net, precision=2):
    net = flt(net, precision)
    return (net, 0.0) if net > 0 else (0.0, -net)


def _sums(item):
    """Per measure [turnover dr, cr, opening dr, cr, closing dr, cr]; the balances are expanded (split by the sign)."""
    sums = []
    for m, (_suffix, precision) in enumerate(MEASURES):
        o_dr, o_cr = _split(item["opening"][m], precision)
        c_dr, c_cr = _split(item["closing"][m], precision)
        sums.append([item["turnover"][2 * m], item["turnover"][2 * m + 1], o_dr, o_cr, c_dr, c_cr])
    return sums


def _report_accounts(filters, levels):
    """Postable accounts of the report: the selected ones (groups expanded) or all that have the first kind;
    a variant keeps the accounts with its code prefixes."""
    prefixes = tuple(filters.get("account_prefixes") or ())
    codes = _chosen_accounts(filters, levels)
    return [code for code in codes if str(code).startswith(prefixes)] if prefixes else codes


def _chosen_accounts(filters, levels):
    if filters.accounts:
        codes = []
        for account in filters.accounts:
            for code in osv._postable_accounts(account):
                if code not in codes and frappe.db.exists("Ledger Account", code):
                    codes.append(code)
        return codes
    leaves = frappe.get_all("Ledger Account", filters={"is_group": 0}, pluck="name", order_by="name")
    return [code for code in leaves if levels[0] in account_kinds(code)]


def get_data(filters):
    filters = prepare_filters(filters)
    levels = as_list(filters.levels)
    if not levels:
        return []
    kind_filters = osv._subconto_filters(filters.subconto_filters)
    organizations = as_list(filters.organizations)
    currency = filters.currency or None
    with_quantity = _with_quantity(filters)
    with_accounts = bool(int(filters.get("with_accounts") or 0))
    begin, end = getdate(filters.date_from), add_days(getdate(filters.date_to), 1)

    def blank():
        return {"turnover": [0.0] * 6, "opening": [0.0] * 3, "closing": [0.0] * 3}

    cells, by_account = {}, {}  # values of the levels -> amounts; (values, account) -> amounts
    for code in _report_accounts(filters, levels):
        kinds = account_kinds(code)[:MAX_SLOTS]
        if any(kind not in kinds for kind in kind_filters):
            continue
        only = {kind for kind, turnover_only in osv._account_kinds(code) if turnover_only}
        slots = [kinds.index(kind) if kind in kinds else None for kind in levels]
        if all(slot is None for slot in slots):
            continue
        flt_slots = [(kinds.index(kind), values) for kind, values in kind_filters.items()]
        slow = bool(only & (set(levels) | set(kind_filters)))
        group = aq.Group([code], level_slots=slots, filters=flt_slots, slow=slow)
        args = dict(organizations=organizations, currency=currency, by_currency=False, n_levels=len(levels))

        def add(values, part, vec):
            for store, key in ((cells, tuple(values)), (by_account, (tuple(values), code))):
                row = store.setdefault(key, blank())[part]
                for i, value in enumerate(vec):
                    row[i] += value

        for (_code, values, _cur), vec in aq.acc_turnover(REGISTER, begin, end, [group], **args).items():
            add(values, "turnover", vec)
        if slow:
            continue
        for at, part in ((add_days(begin, -1), "opening"), (getdate(filters.date_to), "closing")):
            for (_code, values, _cur), res in aq.acc_balance(REGISTER, at, [group], **args).items():
                add(values, part, [res["amount"], res["quantity"], res["currency_amount"]])

    present = osv._presenter()

    def shown(depth, value):
        return present(levels[depth], value)

    def visible(sums):
        return any(flt(v, MEASURES[m][1]) for m in range(3) for v in sums[m])

    # nodes: prefix of the values -> sums; a group is the sum of the expanded balances of its lowest-level rows
    nodes = {}
    for key, item in cells.items():
        sums = _sums(item)
        if not visible(sums):
            continue
        for depth in range(1, len(key) + 1):
            node = nodes.setdefault(key[:depth], [[0.0] * 6 for _m in MEASURES])
            for m in range(3):
                for i, value in enumerate(sums[m]):
                    node[m][i] += value

    accounts_of = {}
    if with_accounts:
        for (values, code), item in by_account.items():
            sums = _sums(item)
            if visible(sums):
                accounts_of.setdefault(values, []).append((code, sums))

    def row_of(label, sums, indent, **extra):
        row = {"group_value": label, "indent": indent}
        for m, (suffix, precision) in enumerate(MEASURES):
            if (m == 1 and not with_quantity) or (m == 2 and not currency):
                continue
            t_dr, t_cr, o_dr, o_cr, c_dr, c_cr = sums[m]
            row.update(
                {
                    f"opening{suffix}_dr": flt(o_dr, precision),
                    f"opening{suffix}_cr": flt(o_cr, precision),
                    f"turnover{suffix}_dr": flt(t_dr, precision),
                    f"turnover{suffix}_cr": flt(t_cr, precision),
                    f"closing{suffix}_dr": flt(c_dr, precision),
                    f"closing{suffix}_cr": flt(c_cr, precision),
                }
            )
        row.update(extra)
        return row

    data = []

    def walk(prefix):
        children = sorted(
            (k for k in nodes if len(k) == len(prefix) + 1 and k[: len(prefix)] == prefix),
            key=lambda k: (shown(len(prefix), k[-1]) or "").lower(),
        )
        for child in children:
            depth = len(child) - 1
            subconto = {kind: child[i] for i, kind in enumerate(levels[: depth + 1]) if child[i]}
            extra = {
                "object_kind": levels[depth],
                "object_value": child[-1],
                # the card of the subconto value: the kinds and values of the row, the selected accounts, the period
                "drill_subconto": subconto,
                "drill_accounts": list(filters.accounts),
            }
            data.append(row_of(shown(depth, child[-1]), nodes[child], depth, **extra))
            if len(child) < len(levels):
                walk(child)
            else:
                for code, sums in sorted(accounts_of.get(child, ())):
                    data.append(row_of(code, sums, depth + 1, drill_account=code, drill_subconto=subconto))

    walk(())
    return data
