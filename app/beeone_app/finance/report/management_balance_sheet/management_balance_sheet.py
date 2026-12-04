"""FIN-003 report structure of the management balance sheet.

Calculation (FIN-301...FIN-305) and parameter checks (FIN-300) belong to the
behavior tasks; this module defines the filter, column and variant contract
and returns an empty data set.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import getdate, today

AMOUNT_IN = ["Валюта обліку", "Валюта розрахунків"]
EXPAND_BY = ["Рахунки", "Субконто"]

FILTERS = [
    {"fieldname": "as_of_date", "label": "As of Date", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "compare_date", "label": "Compare with Date", "fieldtype": "Date"},
    {
        "fieldname": "amount_in",
        "label": "Show in",
        "fieldtype": "Select",
        "options": "\n".join(AMOUNT_IN),
        "default": AMOUNT_IN[0],
        "reqd": 1,
    },
    {
        "fieldname": "expand_by",
        "label": "Expand by",
        "fieldtype": "Select",
        "options": "\n".join(EXPAND_BY),
        "default": EXPAND_BY[0],
        "reqd": 1,
    },
    {"fieldname": "include_current_result", "label": "Include Current Result", "fieldtype": "Check", "default": 1},
]

VARIANTS = [
    {"name": "Скорочений", "grouping": ["section", "account_group"], "filters": {}},
    {
        "name": "Детальний",
        "grouping": ["section", "account", "subconto"],
        "filters": {"expand_by": "Субконто"},
    },
    {"name": "У динаміці", "grouping": ["section", "account_group", "month"], "filters": {}},
]


def get_filters():
    """Return an independent copy of the filter definitions with today's default date."""
    filters = deepcopy(FILTERS)
    filters[0]["default"] = today()
    return filters


def get_variants():
    """Return an independent copy of the report variants."""
    return deepcopy(VARIANTS)


def is_dynamics(filters):
    if not filters:
        return False
    variant = filters.get("variant") or filters.get("report_variant")
    if variant and (variant in ("У динаміці", "у динаміці", "Dynamics", "dynamics")):
        return True
    if filters.get("dynamics") or filters.get("is_dynamics"):
        return True
    grouping = filters.get("grouping")
    if grouping and "month" in grouping:
        return True
    return False


def get_columns(filters=None):
    filters = filters or {}
    if is_dynamics(filters):
        from beeone_app.finance.report.management_balance_sheet.dynamics import get_columns as get_dynamics_columns

        return get_dynamics_columns(filters)

    columns = [
        {"fieldname": "label", "label": "Item", "fieldtype": "Data", "width": 300},
        {"fieldname": "balance", "label": "Amount at Date", "fieldtype": "Float", "precision": 2, "width": 140},
    ]
    if filters.get("compare_date"):
        columns.append(
            {
                "fieldname": "balance_compare",
                "label": "Amount at Compare Date",
                "fieldtype": "Float",
                "precision": 2,
                "width": 140,
            }
        )
        columns.append({"fieldname": "change", "label": "Change", "fieldtype": "Float", "precision": 2, "width": 140})
    columns.append({"fieldname": "share", "label": "Share", "fieldtype": "Percent", "precision": 1, "width": 90})
    columns.append({"fieldname": "quantity", "label": "Quantity", "fieldtype": "Float", "precision": 3, "width": 110})
    return columns


FUTURE_DATE = "Дата балансу не може бути в майбутньому"
COMPARE_DATE = "Дата порівняння має бути раніше за дату балансу"
MIXED_CURRENCY = "Для показу у валюті розрахунків залишки мають бути в одній валюті"


def _allowed_organizations():
    """The organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def _balance_currencies(filters, organizations):
    """Distinct currencies of the currency-accounted entries up to the balance date."""
    conditions = {"posting_date": ["<=", getdate(filters.as_of_date)], "currency": ["is", "set"]}
    if filters.get("organization"):
        conditions["organization"] = filters.organization
    elif organizations is not None:
        conditions["organization"] = ["in", organizations or [""]]
    return frappe.get_all("Management Entry", filters=conditions, pluck="currency", distinct=True)


def validate_filters(filters):
    """Apply defaults and check the parameters; returns the message for a cleared compare date or None."""
    filters.setdefault("as_of_date", today())
    for key, default in (("amount_in", AMOUNT_IN[0]), ("expand_by", EXPAND_BY[0]), ("include_current_result", 1)):
        if not filters.get(key):
            filters[key] = default
    if getdate(filters.as_of_date) > getdate(today()):
        frappe.throw(_(FUTURE_DATE))

    message = None
    if filters.get("compare_date") and getdate(filters.compare_date) >= getdate(filters.as_of_date):
        filters.compare_date = None
        message = _(COMPARE_DATE)

    organizations = _allowed_organizations()
    if filters.get("organization"):
        if organizations is not None and filters.organization not in organizations:
            frappe.throw(_("Немає доступу до організації {0}").format(filters.organization), frappe.PermissionError)
    elif organizations is not None:
        filters.organizations = organizations

    if filters.amount_in == AMOUNT_IN[1] and len(_balance_currencies(filters, organizations)) > 1:
        frappe.throw(_(MIXED_CURRENCY))
    return message


REPORT = "Management Balance Sheet"


def get_report_structure(filters=None):
    """The tab «Структура» of the balance: the sections and their lines are the blank, so the levels give only how deep
    the lines open (the accounts, the subconto with «Детальний») and the months of «У динаміці»; their order stays
    the one of the balance. The resource is the amount at the date over the one at the compare date."""
    from beeone_app.ledger.report import structure

    filters = frappe._dict(filters or {})
    default = ["section", "account"]
    if filters.get("expand_by") == EXPAND_BY[1]:
        default.append("subconto")
    if is_dynamics(filters):
        default.append("month")
    return structure.declare(
        [("section", "Section"), ("account", "Account"), ("subconto", "Subconto"), ("month", "Month")],
        default,
        [("amount", "Amount", (("balance", "Amount at Date"), ("balance_compare", "Amount at Compare Date")))],
    )


def apply_structure(filters, settings):
    """The levels the user chose: the subconto open the lines by subconto, the month gives «У динаміці»; an
    «Expand by» set to subconto in the parameters stays."""
    from beeone_app.ledger.report import structure

    levels = structure.chosen_levels(get_report_structure(filters), settings)
    if not levels:
        return filters
    if filters.get("expand_by") != EXPAND_BY[1]:
        filters.expand_by = EXPAND_BY[1] if "subconto" in levels else EXPAND_BY[0]
    if "month" in levels:
        filters.dynamics = 1
    return filters


def execute(filters=None):
    from beeone_app.ledger.report import structure

    filters = frappe._dict(filters or {})
    settings = structure.settings_of(REPORT)
    result = list(report_rows(filters, settings))
    result[0], result[1] = structure.stack(result[0], result[1], get_report_structure(filters), settings)
    return tuple(result)


def report_rows(filters=None, settings=None):
    from beeone_app.ledger.report import structure

    filters = frappe._dict(filters or {})
    message = validate_filters(filters)
    apply_structure(filters, settings or structure.settings_of(REPORT))
    if is_dynamics(filters):
        from beeone_app.finance.report.management_balance_sheet.dynamics import build_rows as build_dynamics_rows
        from beeone_app.finance.report.management_balance_sheet.dynamics import get_columns as get_dynamics_columns

        data = build_dynamics_rows(filters)
        result = [get_dynamics_columns(filters), data]
        if message:
            result.append(message)
        return tuple(result)

    from beeone_app.finance.report.management_balance_sheet.layout import build_rows

    data = build_rows(filters) if filters.get("expand_by") in EXPAND_BY else []
    result = [get_columns(filters), data]
    if message:
        result.append(message)
    return tuple(result)
