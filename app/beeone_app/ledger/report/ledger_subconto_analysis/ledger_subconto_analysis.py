# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-247: Script Report «Ledger Subconto Analysis» (Аналіз субконто).

Source of truth: docs/бухоблік/звіт-аналіз-субконто.md. For every value of one subconto kind: the balance and turnovers
over all accounts that carry the kind, split by account and (on request) by correspondent account.
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate, today

from beeone_app.ledger.queries import REGISTER
from beeone_app.ledger.report import structure
from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as osv
from beeone_app.ledger.report.ledger_subconto_trial_balance import ledger_subconto_trial_balance as lstb

REPORT = "Ledger Subconto Analysis"
ROLES = lstb.ROLES

DETAIL_NONE = "Без деталізації"
DETAIL_ACCOUNTS = "Рахунки"
DETAIL_CORR = "Рахунки і кор. рахунки"
DETAILS = (DETAIL_NONE, DETAIL_ACCOUNTS, DETAIL_CORR)

VARIANT_COUNTERPARTIES = "За контрагентами"
VARIANT_EMPLOYEES = "За працівниками"
VARIANTS = {
    VARIANT_COUNTERPARTIES: {"subconto_kind": "counterparty", "accounts": [], "detail": DETAIL_ACCOUNTS},
    VARIANT_EMPLOYEES: {"subconto_kind": "employee", "accounts": ["372", "661", "663"], "detail": DETAIL_ACCOUNTS},
}

NO_KIND = "Вкажіть вид субконто"
PERIOD_ORDER = lstb.PERIOD_ORDER
NO_ORGANIZATION = lstb.NO_ORGANIZATION
NO_LEDGER = lstb.NO_LEDGER
ACCOUNT_WITHOUT_KIND = "Рахунок {0} не має виду субконто {1}"
BAD_DETAIL = "Недопустима деталізація: {0}"
BAD_VARIANT = "Невідомий варіант звіту: {0}"
HEADER = "Аналіз субконто: {0} за {1} – {2}"
NO_ACCESS = "Немає доступу до звіту «Аналіз субконто»"

SUMS = ("opening_dr", "opening_cr", "turnover_dr", "turnover_cr", "closing_dr", "closing_cr")


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return lstb.get_organization_choices(txt)


@frappe.whitelist()
def get_account_choices(subconto_kind=None, txt=""):
    """Accounts that have the chosen kind of subconto."""
    check_access()
    return lstb.get_account_choices([subconto_kind] if subconto_kind else [], txt)


@frappe.whitelist()
def get_variants():
    check_access()
    return list(VARIANTS)


@frappe.whitelist()
def get_variant_filters(variant):
    """Parameters that a report variant sets (the period and the organizations stay as they are)."""
    check_access()
    if variant not in VARIANTS:
        frappe.throw(_(BAD_VARIANT).format(variant))
    return dict(VARIANTS[variant], subconto_values=None)


def defaults(on_date=None):
    day = getdate(on_date or today())
    organization = osv._main_organization()
    return {
        "date_from": get_first_day(day),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "subconto_kind": None,
        "subconto_values": [],
        "accounts": [],
        "detail": DETAIL_ACCOUNTS,
    }


def prepare_filters(filters):
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    filters.organizations = lstb.as_list(filters.organizations)
    filters.accounts = lstb.as_list(filters.accounts)
    filters.subconto_values = lstb.as_list(filters.subconto_values)
    return filters


def validate_filters(filters):
    if not filters.subconto_kind:
        frappe.throw(_(NO_KIND))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if not filters.organizations:
        frappe.throw(_(NO_ORGANIZATION))
    allowed = set(lstb.organization_choices(filters.date_to))
    for organization in filters.organizations:
        if organization not in allowed:
            frappe.throw(_(NO_LEDGER).format(organization))
    if filters.detail not in DETAILS:
        frappe.throw(_(BAD_DETAIL).format(filters.detail))
    for account in filters.accounts:
        if not _kind_slots(account, filters.subconto_kind):
            frappe.throw(_(ACCOUNT_WITHOUT_KIND).format(account, filters.subconto_kind))


def _kind_slots(account, kind):
    """Postable accounts of ``account`` (itself or its leaves) that carry ``kind``: {code: (slot, turnover_only)}."""
    result = {}
    for code in osv._postable_accounts(account):
        kinds = osv._account_kinds(code)
        for slot, (name, only) in enumerate(kinds):
            if name == kind:
                result[code] = (slot, only)
    return result


def _groups(filters):
    """(aq.Group per postable account, {code: slot}). One level: the value of the kind."""
    kind = filters.subconto_kind
    accounts = filters.accounts or lstb.accounts_with_kinds([kind])
    slots = {}
    for account in accounts:
        for code, (slot, only) in _kind_slots(account, kind).items():
            slots[code] = (slot, only)
    values = filters.subconto_values
    # a dynamic kind (a settlement document) is grouped with its DocType: same numbers of different kinds apart (T-2563)
    typed = bool(frappe.get_cached_value("Subconto Kind", kind, "is_dynamic"))
    groups = [
        aq.Group([code], level_slots=[slot], filters=[(slot, values)] if values else [], slow=only, typed=[slot] if typed else ())
        for code, (slot, only) in sorted(slots.items())
    ]
    return groups, {code: slot for code, (slot, _only) in slots.items()}


def get_report_structure(filters=None):
    """The tab «Структура»: subconto value → account (the account when the detail asks for it, as by default); the
    resources are the balances and the turnover, Dr over Cr."""
    detail = (filters or {}).get("detail") or DETAIL_ACCOUNTS
    return structure.declare(
        [("value", "Subconto"), ("account", "Account"), structure.registrar_dimension()],
        ["value"] if detail == DETAIL_NONE else ["value", "account"],
        structure.side_resources(
            (("opening", "Opening Balance"), ("turnover", "Turnover"), ("closing", "Closing Balance"))
        ),
    )


def execute(filters=None):
    check_access()
    filters = prepare_filters(filters)
    validate_filters(filters)
    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    filters._levels = structure.chosen_levels(report, settings)
    message = _(HEADER).format(
        frappe.db.get_value("Subconto Kind", filters.subconto_kind, "kind_name") or filters.subconto_kind,
        getdate(filters.date_from).strftime("%d.%m.%Y"),
        getdate(filters.date_to).strftime("%d.%m.%Y"),
    )
    columns, data = structure.stack(get_columns(filters), get_data(filters), report, settings, bold=False)
    return columns, data, message


def get_columns(filters=None):
    def money(fieldname, label):
        return {"fieldname": fieldname, "label": _(label), "fieldtype": "Currency", "precision": 2, "width": 130}

    return [
        {"fieldname": "label", "label": _("Subconto"), "fieldtype": "Data", "width": 320},
        {"fieldname": "code", "label": _("Code"), "fieldtype": "Data", "width": 140},
        money("opening_dr", "Opening Debit"),
        money("opening_cr", "Opening Credit"),
        money("turnover_dr", "Turnover Debit"),
        money("turnover_cr", "Turnover Credit"),
        money("closing_dr", "Closing Debit"),
        money("closing_cr", "Closing Credit"),
    ]


def _split(net):
    net = flt(net, 2)
    return (net, 0.0) if net > 0 else (0.0, -net)


def _zero(cell):
    return all(not flt(cell[key], 2) for key in SUMS)


def _cell(opening_net, debit, credit):
    """Expanded balances of one (account, value): opening, turnover and closing."""
    opening_dr, opening_cr = _split(opening_net)
    closing_dr, closing_cr = _split(opening_net + debit - credit)
    return {
        "opening_dr": opening_dr,
        "opening_cr": opening_cr,
        "turnover_dr": flt(debit, 2),
        "turnover_cr": flt(credit, 2),
        "closing_dr": closing_dr,
        "closing_cr": closing_cr,
    }


def _present(filters):
    return osv._presenter()


def get_data(filters):
    filters = prepare_filters(filters) if not isinstance(filters, frappe._dict) else filters
    groups, slots = _groups(filters)
    if not groups:
        return []
    organizations = filters.organizations
    begin, end = getdate(filters.date_from), add_days(getdate(filters.date_to), 1)
    opening = aq.acc_balance(REGISTER, add_days(begin, -1), groups, organizations, n_levels=1)
    turnover = aq.acc_turnover(REGISTER, begin, end, groups, organizations, n_levels=1)

    cells = {}  # (value, account) -> cell
    for (account, (value,), _cur), values in opening.items():
        if value:
            cells.setdefault((value, account), [0.0, 0.0, 0.0])[0] += values["amount"]
    for (account, (value,), _cur), vec in turnover.items():
        if value:
            entry = cells.setdefault((value, account), [0.0, 0.0, 0.0])
            entry[1] += vec[0]
            entry[2] += vec[1]

    by_value = {}
    for (value, account), (open_net, debit, credit) in cells.items():
        cell = _cell(open_net, debit, credit)
        if not _zero(cell):
            by_value.setdefault(value, {})[account] = cell

    levels = structure.registrar_last(filters.get("_levels"))
    if levels and structure.REGISTRAR in levels:
        # «Документ-реєстратор» (the innermost level): the correspondence is of the groups, not of the documents
        cells, moments = _registrar_cells(groups, cells, organizations, begin, end)
        return _regrouped(filters, None, {}, levels, cells, moments)
    corr = _corr_turnovers(filters, slots, by_value) if filters.detail == DETAIL_CORR else {}
    if levels:
        return _regrouped(filters, by_value, corr, levels)
    return _rows(filters, by_value, corr)


def _registrar_cells(groups, cells, organizations, begin, end):
    """The cells (value, account, registrar): the row «Залишок на початок» (registrar "") of a value and an account
    keeps its opening and closing balance (so the groups above are as without the level), a document its turnover; the
    balances of the documents run in structure.finish_registrars."""
    turnover, moments = structure.registrar_turnover(groups, begin, end, organizations, n_levels=1)
    out = []
    for (value, account), (open_net, debit, credit) in cells.items():
        cell = _cell(open_net, debit, credit)
        if _zero(cell):
            continue
        out.append(dict(cell, turnover_dr=0.0, turnover_cr=0.0, subconto_value=value, account=account, registrar=""))
    for (account, (value,), _cur, reg), vec in turnover.items():
        if not value or not reg or (value, account) not in cells:
            continue
        cell = {key: 0.0 for key in SUMS}
        cell.update(turnover_dr=flt(vec[0], 2), turnover_cr=flt(vec[1], 2))
        if not _zero(cell):
            out.append(dict(cell, subconto_value=value, account=account, registrar=reg))
    return out, moments


def _regrouped(filters, by_value, corr, levels, cells=None, moments=None):
    """The cells (value, account) under the levels the user chose; the correspondent accounts of the detail stay
    under a row of one value and one account. With «Документ-реєстратор» the cells are given (`_registrar_cells`)."""
    present = _present(filters)
    kind = filters.subconto_kind
    if cells is None:
        cells = [
            dict(cell, subconto_value=value, account=account)
            for value, accounts in by_value.items()
            for account, cell in accounts.items()
        ]
    dimensions = {
        "value": (
            lambda row: row["subconto_value"],
            lambda row: present(kind, row["subconto_value"]),
            lambda row: (present(kind, row["subconto_value"]) or "").lower(),
        ),
        "account": (lambda row: row["account"], lambda row: row["account"]),
    }
    by_registrar = structure.REGISTRAR in levels
    if by_registrar:
        titles = structure.registrar_titles({row["registrar"] for row in cells})
        order = structure.registrar_order(moments or {})
        dimensions[structure.REGISTRAR] = (
            lambda row: row["registrar"], lambda row: titles.get(row["registrar"]), lambda row: order(row["registrar"])
        )
    rows = []
    for row in structure.regroup(cells, levels, dimensions, dict.fromkeys(SUMS, "sum"), label_field="label"):
        known = levels[: levels.index(row["group_dimension"]) + 1]
        value = row.get("subconto_value") if "value" in known else None
        account = row.get("account") if "account" in known else None
        row["code"] = aq.split_typed(value)[1] if value and row["group_dimension"] == "value" else ""
        if value and account:
            row.update(row_type="account", drill=drill_account(filters, value, account))
        elif value:
            row.update(row_type="value", drill=drill_value(filters, value))
        rows.append(row)
        if by_registrar or not (value and account and len(known) == len(levels)):
            continue
        for corr_account, (debit, credit) in sorted(corr.get((value, account), {}).items()):
            rows.append(
                {
                    "label": corr_account, "code": "", "indent": row["indent"] + 1, "subconto_value": value,
                    "account": account, "corr_account": corr_account, "row_type": "corr",
                    "turnover_dr": debit, "turnover_cr": credit,
                    "drill": drill_corr(filters, value, account, corr_account, debit, credit),
                }
            )
    if by_registrar:
        rows = structure.finish_registrars(rows, (("", 2),), "label")
    return rows


def _corr_turnovers(filters, slots, by_value):
    """{(value, account): {corr account: (debit, credit)}} read from the entries."""
    organizations = filters.organizations
    begin, end = getdate(filters.date_from), add_days(getdate(filters.date_to), 1)
    result = {}
    for value, accounts in by_value.items():
        for account in accounts:
            group = aq.Group([account], filters=[(slots[account], [aq.split_typed(value)[1]])])
            for (_acc, corr_account), (debit, credit) in aq.acc_corr_turnover(
                REGISTER, begin, end, [group], organizations
            ).items():
                if flt(debit, 2) or flt(credit, 2):
                    result.setdefault((value, account), {})[corr_account] = (flt(debit, 2), flt(credit, 2))
    return result


def _rows(filters, by_value, corr):
    present = _present(filters)
    kind = filters.subconto_kind
    rows = []
    for value in sorted(by_value, key=lambda v: (present(kind, v) or "").lower()):
        accounts = by_value[value]
        total = {key: flt(sum(cell[key] for cell in accounts.values()), 2) for key in SUMS}
        rows.append(
            dict(total, label=present(kind, value), code=aq.split_typed(value)[1], indent=0, subconto_value=value, row_type="value",
                 drill=drill_value(filters, value))
        )
        if filters.detail == DETAIL_NONE:
            continue
        for account in sorted(accounts):
            rows.append(
                dict(accounts[account], label=account, code="", indent=1, subconto_value=value, account=account,
                     row_type="account", drill=drill_account(filters, value, account))
            )
            for corr_account, (debit, credit) in sorted(corr.get((value, account), {}).items()):
                rows.append(
                    {
                        "label": corr_account, "code": "", "indent": 2, "subconto_value": value, "account": account,
                        "corr_account": corr_account, "row_type": "corr",
                        "turnover_dr": debit, "turnover_cr": credit,
                        "drill": drill_corr(filters, value, account, corr_account, debit, credit),
                    }
                )
    return rows


def _period(filters):
    return {"date_from": str(getdate(filters.date_from)), "date_to": str(getdate(filters.date_to))}


def drill_value(filters, value):
    """Card of the subconto value (BUH-248): one organization, as the card is a running balance of one."""
    return {
        "report": "Ledger Subconto Card",
        "filters": dict(
            _period(filters),
            organization=filters.organizations[0],
            subconto_filters=json.dumps({filters.subconto_kind: [aq.split_typed(value)[1]]}),
            accounts=filters.accounts,
        ),
    }


def drill_account(filters, value, account):
    """Card of the account with the value as the selection."""
    return {
        "report": "Ledger Account Card",
        "filters": dict(
            _period(filters),
            organization=filters.organizations[0],
            account=account,
            subconto_filters=json.dumps({filters.subconto_kind: [aq.split_typed(value)[1]]}),
        ),
    }


def drill_corr(filters, value, account, corr_account, debit, credit):
    """Journal of the entries between the account and the correspondent account for the value."""
    own_debit = flt(debit, 2) >= flt(credit, 2)
    return {
        "report": "Ledger Journal",
        "filters": dict(
            _period(filters),
            organizations=filters.organizations,
            account_dr=[account if own_debit else corr_account],
            account_cr=[corr_account if own_debit else account],
            subconto_value=aq.split_typed(value)[1],
        ),
    }
