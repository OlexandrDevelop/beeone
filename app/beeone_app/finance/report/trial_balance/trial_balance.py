"""FIN-005 report structure: Trial Balance, management (1C: Отчет.ОборотноСальдоваяВедомость).

Filters, columns and variants; the calculation by accounts is in calc.py (FIN-341,
periods in periods.py), the parameter checks are FIN-340.
"""

import json
from copy import deepcopy
from pathlib import Path

import frappe
from frappe import _
from frappe.utils import getdate, get_first_day, get_last_day, nowdate

SHOW_TURNOVER = "Обороти"
SHOW_BALANCE = "Тільки сальдо"
SHOW_BOTH = "Обороти і сальдо"

# (fieldname, label, precision, group of the "show" option it belongs to)
_AMOUNTS = [
    ("opening_debit", "Opening Debit", "opening"),
    ("opening_credit", "Opening Credit", "opening"),
    ("turnover_debit", "Turnover Debit", "turnover"),
    ("turnover_credit", "Turnover Credit", "turnover"),
    ("closing_debit", "Closing Debit", "closing"),
    ("closing_credit", "Closing Credit", "closing"),
]

VARIANTS = {
    "За рахунками": {"subconto_levels": "0"},
    "З субконто": {"subconto_levels": "1"},
    "По одному рахунку": {"account_required": 1, "subconto_levels": "3"},
    "Розрахунки з контрагентами": {"accounts": ["30", "31"], "grouping": ["counterparty", "contract"]},
}


def get_filters():
    """Return an independent copy of the report filter definitions."""
    path = Path(__file__).with_name("trial_balance.json")
    return deepcopy(json.loads(path.read_text(encoding="utf-8"))["filters"])


def get_default_filters(today=None):
    """Defaults of the parameters; period is the current month."""
    today = getdate(today or nowdate())
    return {
        "period_from": str(get_first_day(today)),
        "period_to": str(get_last_day(today)),
        "subconto_levels": "1",
        "show": SHOW_BOTH,
        "show_off_balance": 0,
        "only_with_movement": 0,
    }


def get_columns(filters=None):
    """Columns for the chosen `show` option: opening_*, turnover_*, closing_* and the same parts of quantity_* and currency_amount_*."""
    show = (filters or {}).get("show") or SHOW_BOTH
    groups = {
        SHOW_TURNOVER: {"turnover"},
        SHOW_BALANCE: {"opening", "closing"},
    }.get(show, {"opening", "turnover", "closing"})
    columns = [
        {"fieldname": "account", "label": "Account", "fieldtype": "Link", "options": "Management Account", "width": 200},
        {"fieldname": "subconto", "label": "Subconto", "fieldtype": "Data", "width": 220},
    ]
    for fieldname, label, group in _AMOUNTS:
        if group in groups:
            columns.append({"fieldname": fieldname, "label": label, "fieldtype": "Currency", "precision": 2, "width": 130})
    # quantity and currency amount (FIN-343) sit in the same debit/credit parts of the same groups
    for prefix, title, precision in (("quantity_", "Quantity", 3), ("currency_amount_", "Currency Amount", 2)):
        for fieldname, label, group in _AMOUNTS:
            if group in groups:
                columns.append(
                    {"fieldname": prefix + fieldname, "label": f"{title}: {label}", "fieldtype": "Float", "precision": precision, "width": 120}
                )
    return columns


def _leaf_accounts(account):
    """Sub-accounts (non-group, not marked for deletion) of a group; the account itself when it is not a group."""
    row = frappe.db.get_value("Management Account", account, ["is_group", "lft", "rgt"], as_dict=True)
    if not row:
        frappe.throw(_("Account {0} not found").format(account))
    if not row.is_group:
        return [account]
    return frappe.get_all(
        "Management Account",
        filters={"lft": [">", row.lft], "rgt": ["<", row.rgt], "is_group": 0, "deletion_mark": 0},
        order_by="code",
        pluck="name",
    )


@frappe.whitelist()
def get_subconto_types(account):
    """Subconto types (reference_doctype by row order) of an account, or the shared ones of a group's sub-accounts.

    Different sets in a group: no types, the subconto filters are unavailable.
    """
    if not account:
        return []
    return _shared_types(_leaf_accounts(account))


def _shared_types(accounts):
    """Subconto types shared by all `accounts` (same list, same order); else none."""
    sets = []
    for name in accounts:
        rows = frappe.get_all(
            "Management Account Subconto",
            filters={"parent": name, "parenttype": "Management Account"},
            fields=["reference_doctype"],
            order_by="idx",
        )
        sets.append([r.reference_doctype for r in rows])
    if not sets:
        return []
    return sets[0] if all(s == sets[0] for s in sets) else []


def validate_filters(filters):
    """Server checks of the parameters (FIN-340). Fills subconto_type_1…3 and `accounts` (expanded group)."""
    from beeone_app.finance.report.trial_balance import variants

    filters = variants.apply(frappe._dict(filters or {}))

    if filters.get("period_from") and filters.get("period_to") and getdate(filters.period_from) > getdate(filters.period_to):
        frappe.throw(_("Дата початку періоду не може бути пізніше дати закінчення"))

    organization = filters.get("organization")
    if organization:
        frappe.has_permission("Organization", "read", doc=organization, throw=True)

    account = filters.get("account")
    levels = int(filters.get("subconto_levels") or 0)
    # Docs ask for an account/group for any level > 0, but the default level is 1 with no account: only 2 and 3 require it.
    if levels >= 2 and not account and not filters.get("preset_accounts"):
        frappe.throw(_("Для розгортання за субконто вкажіть рахунок або групу рахунків"))

    types = []
    if filters.get("preset_accounts"):
        types = _shared_types(filters.accounts)
    else:
        filters.accounts = []
    if account:
        if frappe.db.get_value("Management Account", account, "deletion_mark"):
            frappe.throw(_("Рахунок {0} позначений на видалення").format(account))
        filters.accounts = _leaf_accounts(account)
        types = get_subconto_types(account)
    for i in (1, 2, 3):
        filters[f"subconto_type_{i}"] = types[i - 1] if i <= len(types) else None

    # subconto 2/3 without subconto 1 is allowed only in the variant «По одному рахунку»
    if filters.get("variant") != variants.SINGLE_ACCOUNT and not filters.get("subconto_1"):
        if filters.get("subconto_2") or filters.get("subconto_3"):
            frappe.throw(_("Вкажіть спочатку субконто 1"))

    for i in (1, 2, 3):
        value = filters.get(f"subconto_{i}")
        if not value:
            continue
        expected = filters.get(f"subconto_type_{i}")
        if not expected:
            frappe.throw(_("Відбір за субконто {0} недоступний").format(i))
        if not frappe.db.exists(expected, value):
            frappe.throw(_("Субконто „{0}“ має бути типу {1}").format(_(expected), expected))

    currency = filters.get("currency")
    if currency and account:
        non_currency = [
            a for a in filters.accounts if not frappe.db.get_value("Management Account", a, "currency_accounting")
        ]
        if non_currency and len(non_currency) == len(filters.accounts):
            frappe.throw(_("Рахунок {0} не ведеться у валюті").format(account))
    return filters


REPORT = "Trial Balance"
STAGES = (("opening", "Opening"), ("turnover", "Turnover"), ("closing", "Closing"))


def get_report_structure(filters=None):
    """The tab «Структура»: accounts → subconto 1…3 (the default follows «subconto_levels», 1); the subconto keep the
    order of the account, so the levels give how deep the accounts open. The resources are the balances and the
    turnover Dr over Cr, also of the quantity and the currency amount."""
    from beeone_app.ledger.report import structure

    depth = int((filters or {}).get("subconto_levels") or get_default_filters()["subconto_levels"])
    resources = []
    for prefix, title in (("", None), ("quantity_", "Quantity"), ("currency_amount_", "Currency Amount")):
        for stage, label in STAGES:
            resources.append(
                (
                    f"{prefix}{stage}",
                    f"{_(title)}: {_(label)}" if title else label,
                    ((f"{prefix}{stage}_debit", "Dr"), (f"{prefix}{stage}_credit", "Cr")),
                )
            )
    return structure.declare(
        [("account", "Account"), ("subconto_1", "Subconto 1"), ("subconto_2", "Subconto 2"), ("subconto_3", "Subconto 3"),
         ("registrar", "Документ-реєстратор")],
        ["account", *[f"subconto_{i}" for i in range(1, depth + 1)]],
        resources,
    )


def apply_structure(filters, settings, given):
    """The levels the user chose give `subconto_levels` (they replace the variant); a level given in the parameters
    stays. Two and three levels need an account or the preset accounts of the variant, otherwise one opens.
    «Документ-реєстратор» puts the documents of the period under the deepest rows (calc._registrar_rows)."""
    from beeone_app.ledger.report import structure

    levels = structure.chosen_levels(get_report_structure(), settings) if settings.get("groupings") else None
    filters._by_registrar = bool(levels and "registrar" in levels)
    if given or not levels:
        return filters
    depth = len([level for level in levels if level.startswith("subconto_")])
    if depth >= 2 and not filters.get("account") and not filters.get("preset_accounts"):
        depth = 1
    filters.subconto_levels = str(depth)
    return filters


def execute(filters=None):
    """Columns and the rows by accounts (FIN-341); subconto, quantity/currency/off-balance (FIN-342, FIN-343), presentation: FIN-344."""
    from beeone_app.finance.report.trial_balance.calc import calculate
    from beeone_app.ledger.report import structure

    filters = frappe._dict(filters or {})
    given = filters.get("subconto_levels") not in (None, "", get_default_filters()["subconto_levels"])
    filters = validate_filters(filters)
    settings = structure.settings_of(REPORT)
    apply_structure(filters, settings, given)
    defaults = get_default_filters()
    for key in ("period_from", "period_to", "show"):
        filters[key] = filters.get(key) or defaults[key]
    return structure.stack(get_columns(filters), calculate(filters), get_report_structure(filters), settings)
