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
# scope -> (functional option that must be on, BeeOne Settings constant)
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
    from beeone_app.company.settings import is_enabled

    return [
        scope
        for scope in SCOPE_LABELS
        if scope not in SCOPE_OPTIONS or is_enabled(SCOPE_OPTIONS[scope])
    ]


def scope_available(scope):
    """True if the scope can be chosen now (its functional option, if any, is on)."""
    return scope in available_scopes()


# --- Value types of a kind (KOM-142) ---------------------------------------------------------
PRIMITIVE_TYPES = ("Data", "Int", "Float", "Currency", "Date", "Datetime", "Check")
LIST_TYPE = "List"
NO_PRECISION_TYPES = ("Date", "Datetime", "Check")
PRECISION_TYPES = ("Data", "Float", "Currency")
PRECISION_DEFAULTS = {"Data": 255, "Float": 3, "Currency": 2}
PRECISION_RANGES = {"Data": (1, 255), "Float": (0, 15), "Currency": (0, 15)}
VALUE_COLUMN = "value"


def _row_get(row, key):
    return row.get(key) if isinstance(row, dict) or hasattr(row, "get") else getattr(row, key, None)


def effective_precision(row):
    """Precision of a value-type row; an empty one means the default of the type."""
    precision = _row_get(row, "precision")
    if precision not in (None, ""):
        return int(precision)
    return PRECISION_DEFAULTS.get(_row_get(row, "value_type"))


def precision_in_range(value_type, precision):
    if precision in (None, "") or value_type not in PRECISION_RANGES:
        return True
    low, high = PRECISION_RANGES[value_type]
    return low <= int(precision) <= high


def selectable_doctypes():
    """DocTypes of catalogs that can be a value type: not single, not child, not system."""
    names = frappe.get_all("Catalog", pluck="catalog_doctype") or []
    result = []
    for name in names:
        meta = frappe.db.get_value(
            "DocType", name, ["issingle", "istable", "custom", "module"], as_dict=True
        )
        if not meta or meta.issingle or meta.istable:
            continue
        if frappe.db.exists("Register", name):
            continue
        result.append(name)
    return sorted(result)


def selectable_types():
    return [*PRIMITIVE_TYPES, LIST_TYPE, *selectable_doctypes()]


def has_values(kind):
    """True when some object holds a non-empty value of the kind."""
    if not kind:
        return False
    for child in _value_tables():
        if not frappe.get_meta(child).istable:
            continue
        if frappe.db.exists(child, {ATTRIBUTE_COLUMN: kind, VALUE_COLUMN: ["is", "set"], "parentfield": VALUES_FIELD}):
            return True
    return False


# --- Effective set of kinds in an object card (KOM-149) ---------------------------------------
SET_DOCTYPE = "Additional Attribute"
DEFAULT_SECTION = "Додатково"
CATEGORY_FIELD = "item_attributes"


def scope_of_doctype(doctype):
    """Scope of the objects of a DocType: a catalog scope, or `document` for any other."""
    return SCOPE_DOCTYPES.get(doctype, "document")


def _existing_values(doctype, name):
    """Rows of `attribute_values` of the object: {kind: [value rows]}."""
    result = {}
    if not name or not frappe.get_meta(doctype).has_field(VALUES_FIELD):
        return result
    rows = frappe.get_all(
        frappe.get_meta(doctype).get_field(VALUES_FIELD).options,
        filters={"parent": name, "parenttype": doctype, "parentfield": VALUES_FIELD},
        fields=["*"],
        order_by="idx",
        ignore_permissions=True,
    )
    for row in rows:
        result.setdefault(row.get(ATTRIBUTE_COLUMN), []).append(row)
    return result


def _kind_entry(kind, required=0, read_only=0, section=None):
    doc = frappe.get_cached_doc(KIND, kind)
    return {
        "attribute_kind": kind,
        "title": doc.get("title") or kind,
        "hint": doc.get("hint") or "",
        "required": 1 if required else 0,
        "read_only": 1 if read_only else 0,
        "section": section or DEFAULT_SECTION,
        "disabled": 1 if doc.get("disabled") else 0,
        "value_types": [
            {k: v for k, v in row.as_dict().items() if k in ("value_type", "precision")}
            for row in doc.get("value_types") or []
        ],
        "list_values": [
            {"list_value": row.list_value, "sort_order": row.sort_order}
            for row in sorted(doc.get("list_values") or [], key=lambda r: (r.sort_order or 0, r.idx))
        ],
    }


def _category_kinds(doctype, name):
    """Kinds of the `item_attributes` of the item's category: [(kind, is_required)]."""
    if doctype != "Item" or not name:
        return []
    category = frappe.db.get_value("Item", name, "category")
    if not category or not frappe.get_meta("Item Category").has_field(CATEGORY_FIELD):
        return []
    rows = frappe.get_all(
        frappe.get_meta("Item Category").get_field(CATEGORY_FIELD).options,
        filters={"parent": category, "parenttype": "Item Category", "parentfield": CATEGORY_FIELD},
        fields=["attribute", "is_required"],
        order_by="idx",
        ignore_permissions=True,
    )
    return [(row.attribute, row.is_required) for row in rows]


def effective_attributes(doctype, name=None, include_existing=False):
    """Kinds offered in the card of an object, in display order (KOM-149).

    Enabled sets of the scope: the predefined «Загальні» first, the rest by code, rows by idx;
    a kind is given once (the first). For an item the kinds of its category follow. A disabled
    kind is not offered, but with `include_existing` it is kept when the object holds its value.
    Empty when the option «Додаткові реквізити» is off.
    """
    from beeone_app.company.settings import is_enabled

    if not is_enabled("use_additional_attributes"):
        return []
    sets = frappe.get_all(
        SET_DOCTYPE,
        filters={"scope": scope_of_doctype(doctype), "disabled": 0},
        fields=["name", "predefined", "code"],
    )
    sets.sort(key=lambda s: (0 if s.predefined else 1, s.code or s.name))
    candidates = []
    for row in sets:
        doc = frappe.get_doc(SET_DOCTYPE, row.name)
        for item in doc.get("attributes") or []:
            if item.attribute_kind:
                candidates.append((item.attribute_kind, item.required_in_set, item.read_only, item.section))
    candidates += [(kind, required, 0, None) for kind, required in _category_kinds(doctype, name)]

    existing = _existing_values(doctype, name) if include_existing else {}
    result, seen = [], set()
    for kind, required, read_only, section in candidates:
        if kind in seen or not frappe.db.exists(KIND, kind):
            continue
        seen.add(kind)
        entry = _kind_entry(kind, required, read_only, section)
        if entry["disabled"] and kind not in existing:
            continue
        result.append(entry)
    return result
