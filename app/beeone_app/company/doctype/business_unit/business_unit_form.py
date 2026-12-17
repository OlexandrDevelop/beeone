# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Field behaviour of the Business Unit form header (KOM-071, FND-004).

Source of truth: docs/компанія/структурні-одиниці.md, "Поведінка полів › Шапка".
Type behaviour (KOM-072): "Тип", "Ордерна схема", "Вид цін роздрібної торгівлі".
Checks on save are KOM-073…KOM-075; the code is given at the first save (next_code).
"""

import frappe
from frappe import _

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Business Unit"
DEFAULT_TYPE = "warehouse"
COPY_KEPT = (
    "parent_business_unit",
    "is_group",
    "unit_type",
    "retail_point_kind",
    "retail_price_type",
    "use_order_scheme",
    "order_scheme_from",
    "use_bins",
    "address",
    "comment",
)

# fields that do not belong to a type: cleared on the switch (after confirmation)
CLEARED_BY_TYPE = {
    "warehouse": ("retail_point_kind", "retail_price_type"),
    "department": (
        "retail_point_kind",
        "retail_price_type",
        "use_order_scheme",
        "order_scheme_from",
        "use_bins",
        "address",
    ),
}
TYPE_TITLES = {"warehouse": "Склад", "retail_store": "Роздрібний магазин", "department": "Підрозділ"}


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


@on_create(DOCTYPE)
def on_create_business_unit(doc):
    """Defaults of a new element; values passed at creation (type, group, is_group) are kept."""
    doc.is_group = 1 if _get(doc, "is_group") else 0
    doc.parent_business_unit = _get(doc, "parent_business_unit") or None
    # a group has no type; an element defaults to a warehouse unless a type was passed
    # T-2938: the list of a kind («Склади», «Магазини», «Підрозділи») creates a unit of its kind
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    kind = ((flags or {}).get("create_context") or {}).get("unit_type")
    if kind not in ("warehouse", "retail_store", "department"):
        kind = None
    doc.unit_type = None if doc.is_group else (kind or _get(doc, "unit_type") or DEFAULT_TYPE)
    doc.deletion_mark = 0
    doc.code = None


@on_copy(DOCTYPE)
def on_copy_business_unit(doc, source):
    for field in COPY_KEPT:
        doc.set(field, _get(source, field, None))
    doc.code = None
    doc.predefined = None
    doc.title = f"{_get(source, 'title', '')} (копія)"
    doc.deletion_mark = 0


@on_change(DOCTYPE, "unit_type")
def on_unit_type_change(doc, row=None):
    """Switch the field set: clear foreign fields (confirmed), fill the defaults of a retail store."""
    unit_type = _get(doc, "unit_type")
    foreign = [f for f in CLEARED_BY_TYPE.get(unit_type, ()) if _get(doc, f)]
    if foreign:
        confirm(
            _("Поля, що не стосуються типу „{0}“, буде очищено. Продовжити?").format(
                TYPE_TITLES.get(unit_type, unit_type)
            ),
            key="clear_foreign_fields",
        )
        for field in foreign:
            doc.set(field, 0 if field in ("use_order_scheme", "use_bins") else None)
    if unit_type == "retail_store":
        from beeone_app.company.settings import get_setting

        if not _get(doc, "retail_point_kind"):
            doc.retail_point_kind = "automated"
        if not _get(doc, "retail_price_type"):
            price_type = get_setting("default_sales_price_type")
            if price_type:
                doc.retail_price_type = price_type


@on_change(DOCTYPE, "use_order_scheme")
def on_use_order_scheme_change(doc, row=None):
    if _get(doc, "use_order_scheme"):
        if not _get(doc, "order_scheme_from"):
            doc.order_scheme_from = frappe.utils.nowdate()
    else:
        doc.order_scheme_from = None


@on_change(DOCTYPE, "deletion_mark")
def on_deletion_mark_change(doc, row=None):
    """Marking a group that has members asks whether to mark them too; unmarking asks nothing.

    The members are returned in the form response (`marked_children`); the mark is not
    spread without the confirmation.
    """
    if not _get(doc, "deletion_mark") or not _get(doc, "is_group") or not _get(doc, "name"):
        return
    from beeone_app.company.doctype.business_unit.business_unit import _self_and_descendants

    children = [c for c in _self_and_descendants(_get(doc, "name")) if c != _get(doc, "name")]
    if not children:
        return
    confirm(_("Позначити також підпорядковані елементи?"), key="mark_children")
    marked = [{"name": c, "deletion_mark": 1} for c in children]
    if isinstance(doc, dict):
        doc["marked_children"] = marked
    else:
        doc.marked_children = marked


@choice(DOCTYPE, "retail_price_type")
def retail_price_type_choice(doc, row=None):
    """Only live price types usable for sales."""
    return {"for_sale": 1, "disabled": 0}
