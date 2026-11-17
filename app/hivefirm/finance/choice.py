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
