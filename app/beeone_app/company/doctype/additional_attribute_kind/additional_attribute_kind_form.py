# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Additional Attribute Kind form (KOM-140, FND-004).

Source of truth: docs/компанія/види-додаткових-реквізитів.md, "Поведінка полів › Шапка".
Code assignment is in AdditionalAttributeKind.assign_code (first save); the checks on
save (scope change of a used kind, uniqueness) are KOM-141.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Additional Attribute Kind"
DEFAULT_SCOPE = "item"
DEFAULT_VALUE_TYPE = "Data"
COPY_KEPT = ("scope", "hint", "required", "comment")


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


@on_create(DOCTYPE)
def on_create_attribute_kind(doc):
    context = _context(doc)
    filters = context.get("filters") or {}
    doc.scope = filters.get("scope") or context.get("scope") or DEFAULT_SCOPE
    doc.required = 0
    doc.disabled = 0
    doc.predefined = 0
    if not doc.get("value_types"):
        doc.append("value_types", {"value_type": DEFAULT_VALUE_TYPE, "precision": None})


@on_copy(DOCTYPE)
def on_copy_attribute_kind(doc, source):
    for field in COPY_KEPT:
        doc.set(field, source.get(field))
    doc.title = (source.get("title") or "") + " (копія)"
    doc.disabled = 0
    doc.predefined = 0
    doc.code = None


# on_change("scope" / "required" / "disabled"): no recalculation and no change of the written
# values — the effect is in the choice filters (KOM-148) and the save checks (KOM-141, KOM-150).


def usage_count(kind):
    """Number of objects that hold a value of the kind (KOM-141: company.attributes)."""
    from beeone_app.company.attributes import usage_count as count

    return count(kind)


def read_only_fields(doc):
    """The code is assigned automatically; the scope is locked once the kind is used."""
    fields = ["code"]
    name = doc.get("name") if hasattr(doc, "get") else getattr(doc, "name", None)
    if name and usage_count(name) > 0:
        fields.append("scope")
    return fields


@choice(DOCTYPE, "scope", message='Область „{значення}“ недоступна: вимкнено відповідну опцію')
def choice_scope(doc, row=None):
    """Scopes tied to a functional option are offered only while the option is on."""
    from beeone_app.company.attributes import available_scopes

    return {"name": ["in", available_scopes()]}


@on_change(DOCTYPE, "value_types.value_type")
def on_change_value_type(doc, row=None):
    """Precision does not apply to Date, Datetime, Check; a catalog type picks values from it."""
    from beeone_app.company.attributes import NO_PRECISION_TYPES

    if row is not None and row.get("value_type") in NO_PRECISION_TYPES:
        row.precision = None


@choice(DOCTYPE, "value_types.value_type", message='Тип „{значення}“ не можна вибрати')
def choice_value_type(doc, row=None):
    """Primitives, the service `List` and catalog DocTypes (not single, child, register, document, system)."""
    from beeone_app.company.attributes import selectable_types

    return {"name": ["in", selectable_types()]}


def readonly_columns(row):
    """`idx` is automatic; `precision` is open only for Data, Float, Currency."""
    from beeone_app.company.attributes import PRECISION_TYPES

    columns = ["idx"]
    if (row.get("value_type") if hasattr(row, "get") else None) not in PRECISION_TYPES:
        columns.append("precision")
    return columns


def list_values_visible(doc):
    """The `list_values` table and its columns show only when `List` is among the types."""
    from beeone_app.company.attributes import LIST_TYPE

    rows = doc.get("value_types") if hasattr(doc, "get") else None
    return any((r.get("value_type") if hasattr(r, "get") else None) == LIST_TYPE for r in rows or [])


def visible_fields(doc):
    fields = {"code", "title", "scope", "hint", "required", "comment", "value_types"}
    if list_values_visible(doc):
        fields.add("list_values")
    return fields


def list_value_readonly_columns(row):
    """`idx` is automatic."""
    return ["idx"]
