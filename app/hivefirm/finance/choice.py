# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Choice restrictions of finance catalogs for consumer documents.

Source of truth: docs/фінанси/напрями-діяльності.md, field "Позначка на видалення"
and "Загальногосподарський" (FIN-452).
"""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg


def business_line_filters(kind=None):
    """Filters for a `business_line` field of a document.

    Marked elements are never offered; documents with income (kind="income")
    do not offer overhead lines either.
    """
    filters = {"deletion_mark": 0}
    if kind == "income":
        filters["is_overhead"] = 0
    return filters


def check_business_line(name, is_income=False):
    """Server check of a business line chosen in a document; consumer documents call it."""
    if not name:
        return
    values = frappe.db.get_value("Business Line", name, ["title", "deletion_mark", "is_overhead"], as_dict=True)
    if not values:
        return
    if values.deletion_mark:
        frappe.throw(
            _("Напрям „{0}“ позначено на видалення").format(values.title),
            title=_("Business Line"),
        )
    if is_income and values.is_overhead:
        frappe.throw(
            _("Доходи не можна віднести на загальногосподарський напрям"),
            title=_("Business Line"),
        )


def _whitelist(fn):
    return frappe.whitelist()(fn) if frappe else fn


def month_starts(period_from, period_to):
    """First days of every month touched by the period."""
    from frappe.utils import add_months, get_first_day, getdate

    cursor, end = get_first_day(getdate(period_from)), getdate(period_to)
    months = []
    while cursor <= end:
        months.append(cursor)
        cursor = add_months(cursor, 1)
    return months


def report_organizations(organization=None):
    """Organizations the report covers: the chosen one or all the user may read."""
    if organization:
        return [organization]
    return frappe.get_list("Organization", pluck="name")


def open_months(filters, organizations=None):
    """Months of the period (first days) that have no closed month closing for some organization."""
    from frappe.utils import get_last_day

    organizations = report_organizations(filters.get("organization")) if organizations is None else organizations
    result = []
    for month in month_starts(filters.get("period_from"), filters.get("period_to")):
        for organization in organizations:
            closed = frappe.db.exists(
                "Month Closing",
                {
                    "organization": organization,
                    "closing_state": "closed",
                    "deletion_mark": 0,
                    "period_month": ["between", [month, get_last_day(month)]],
                },
            )
            if not closed:
                result.append(month)
                break
    return result


def business_line_choice_filters(filters=None):
    """Filters for the `business_line` of Profit And Loss (FIN-360).

    The overhead line is hidden when indirect expenses are allocated and
    every month of the period is closed (the allocation is done).
    """
    import json

    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = filters or {}
    result = business_line_filters()
    allocate = str(filters.get("allocate_indirect") or 0) not in ("0", "", "False", "false")
    if allocate and filters.get("period_from") and filters.get("period_to") and not open_months(filters):
        result["is_overhead"] = 0
    return result


@_whitelist
def business_line_query(filters=None):
    return business_line_choice_filters(filters)


SERVICE_EXPENSE_CLASSES = ("cost_of_goods", "exchange_difference")
SERVICE_PREDEFINED_IDS = ("exchange_gain",)


def check_item_for_document(item, kind, allow_service=False):
    """Server check of an `income_expense_item` chosen in a consumer document (FIN-537).

    `kind` is "income" or "expense". Duplicates the picker filters on the server.
    Only the month closing passes allow_service=True.
    """
    if not item:
        return
    values = frappe.db.get_value(
        "Income Expense Item",
        item,
        ["title", "is_group", "deletion_mark", "item_kind", "expense_class", "predefined_id"],
        as_dict=True,
    )
    if not values:
        return
    title = _("Income Expense Item")
    if values.is_group:
        frappe.throw(_("Не можна вибрати групу „{0}“").format(values.title), title=title)
    if values.deletion_mark:
        frappe.throw(_("Стаття „{0}“ позначена на видалення").format(values.title), title=title)
    if values.item_kind != kind:
        if kind == "expense":
            frappe.throw(_("Стаття „{0}“ не є статтею витрат").format(values.title), title=title)
        frappe.throw(_("Стаття „{0}“ не є статтею доходів").format(values.title), title=title)
    is_service = values.expense_class in SERVICE_EXPENSE_CLASSES or values.predefined_id in SERVICE_PREDEFINED_IDS
    if is_service and not allow_service:
        frappe.throw(_("Стаття „{0}“ службова, її пише закриття місяця").format(values.title), title=title)
