# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Usage of additional attribute kinds in objects (KOM-141).

Source of truth: docs/компанія/види-додаткових-реквізитів.md. An object holds the values of
kinds in its child table `attribute_values` (column `attribute` links to the kind).
"""

import frappe

KIND = "Additional Attribute Kind"
VALUES_FIELD = "attribute_values"
ATTRIBUTE_COLUMN = "attribute"

SCOPE_LABELS = {
    "item": "Номенклатура",
    "item_variant": "Характеристика",
    "counterparty": "Контрагент",
    "contract": "Договір контрагента",
    "organization": "Організація",
    "document": "Документ",
}
# DocType of the objects of a scope; any other DocType is a document
SCOPE_DOCTYPES = {
    "Item": "item",
    "Item Variant": "item_variant",
    "Counterparty": "counterparty",
    "Counterparty Contract": "contract",
    "Organization": "organization",
}
# scope -> (functional option that must be on, HiveFirm Settings constant)
SCOPE_OPTIONS = {
    "contract": "use_contracts",
    "organization": "use_multiple_organizations",
    "item_variant": "use_item_variants",
}


def scope_label(scope):
    return SCOPE_LABELS.get(scope) or scope or ""


def _value_tables():
    """Child DocTypes that hold attribute values: (child DocType)."""
    return frappe.get_all(
        "DocField",
        filters={
            "parenttype": "DocType",
            "fieldname": ATTRIBUTE_COLUMN,
            "fieldtype": "Link",
            "options": KIND,
        },
        pluck="parent",
    )


def _used_objects(kind):
    """Set of (parent DocType, parent name) whose `attribute_values` contain the kind."""
    objects = set()
    if not kind:
        return objects
    for child in _value_tables():
        if not frappe.get_meta(child).istable:
            continue
        rows = frappe.get_all(
            child,
            filters={ATTRIBUTE_COLUMN: kind, "parentfield": VALUES_FIELD},
            fields=["parenttype", "parent"],
            ignore_permissions=True,
        )
        objects.update((row.parenttype, row.parent) for row in rows)
    return objects


def usage_count(kind):
    """Number of objects with a value of the kind in their `attribute_values`."""
    return len(_used_objects(kind))


def usage_scope(kind):
    """Scope of the objects that use the kind (the first in the scope order), or None."""
    scopes = {SCOPE_DOCTYPES.get(doctype, "document") for doctype, _name in _used_objects(kind)}
    for scope in SCOPE_LABELS:
        if scope in scopes:
            return scope
    return None


def available_scopes():
    """Scopes that can be chosen now: those tied to a functional option need it on."""
    from hivefirm.company.settings import is_enabled

    return [
        scope
        for scope in SCOPE_LABELS
        if scope not in SCOPE_OPTIONS or is_enabled(SCOPE_OPTIONS[scope])
    ]
