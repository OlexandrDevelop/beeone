# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Additional Attribute Kind form (KOM-140, FND-004).

Source of truth: docs/компанія/види-додаткових-реквізитів.md, "Поведінка полів › Шапка".
Code assignment is in AdditionalAttributeKind.assign_code (first save); the checks on
save (scope change of a used kind, uniqueness) are KOM-141.
"""

import frappe

from hivefirm.core.forms import on_copy, on_create

DOCTYPE = "Additional Attribute Kind"
DEFAULT_SCOPE = "item"
# attribute sets only list the kind; they are not objects that hold its values
SET_DOCTYPES = ("Additional Attribute Item",)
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
    """Number of objects that refer to the kind (its values in objects), sets excluded."""
    if not kind or not frappe.db.exists(DOCTYPE, kind):
        return 0
    from hivefirm.company.utils import used_in

    return len(set(used_in(DOCTYPE, kind)) - set(SET_DOCTYPES))


def read_only_fields(doc):
    """The code is assigned automatically; the scope is locked once the kind is used."""
    fields = ["code"]
    name = doc.get("name") if hasattr(doc, "get") else getattr(doc, "name", None)
    if name and usage_count(name) > 0:
        fields.append("scope")
    return fields
