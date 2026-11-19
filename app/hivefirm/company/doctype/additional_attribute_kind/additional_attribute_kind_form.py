# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Additional Attribute Kind form (KOM-140, FND-004).

Source of truth: docs/компанія/види-додаткових-реквізитів.md, "Поведінка полів › Шапка".
Code assignment is in AdditionalAttributeKind.assign_code (first save); the checks on
save (scope change of a used kind, uniqueness) are KOM-141.
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_copy, on_create

DOCTYPE = "Additional Attribute Kind"
DEFAULT_SCOPE = "item"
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
    from hivefirm.company.attributes import usage_count as count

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
    from hivefirm.company.attributes import available_scopes

    return {"name": ["in", available_scopes()]}
