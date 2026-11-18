# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Business Unit form header (KOM-071, FND-004).

Source of truth: docs/компанія/структурні-одиниці.md, "Поведінка полів › Шапка".
Checks on save are KOM-072…KOM-075; the code is given at the first save (next_code).
"""

from hivefirm.core.forms import on_copy, on_create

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


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


@on_create(DOCTYPE)
def on_create_business_unit(doc):
    """Defaults of a new element; values passed at creation (type, group, is_group) are kept."""
    doc.is_group = 1 if _get(doc, "is_group") else 0
    doc.parent_business_unit = _get(doc, "parent_business_unit") or None
    # a group has no type; an element defaults to a warehouse unless a type was passed
    doc.unit_type = None if doc.is_group else (_get(doc, "unit_type") or DEFAULT_TYPE)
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
