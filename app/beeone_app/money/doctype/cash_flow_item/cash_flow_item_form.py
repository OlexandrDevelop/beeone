# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Field behaviour of the Cash Flow Item form (GRO-261, FND-004).

Source of truth: docs/гроші/статті-руху-грошових-коштів.md, "Поведінка полів › Шапка".
Checks on save and their texts are GRO-262; choice forms are GRO-263.
"""

import frappe
from frappe import _

from beeone_app.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Cash Flow Item"
CODE_DIGITS = 9
DEFAULT_ACTIVITY = "operating"
COPY_KEPT = ("is_group", "parent_item", "direction", "cash_flow_activity", "comment")
GROUP_CLEARED = ("direction", "cash_flow_activity")
PREDEFINED_READ_ONLY = ("direction", "parent_item")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def next_code():
    """Next code: the largest numeric code + 1, padded with zeros to 9 digits."""
    codes = frappe.get_all(DOCTYPE, pluck="code")
    numbers = [int(c) for c in codes if c and str(c).isdigit()]
    return str(max(numbers, default=0) + 1).zfill(CODE_DIGITS)


def _parent_direction(parent):
    if not parent:
        return None
    return frappe.db.get_value(DOCTYPE, parent, "direction") or None


def _children(name):
    return frappe.get_all(DOCTYPE, filters={"parent_item": name}, pluck="name")


def _descendants(name):
    """All descendants by parent_item, independent of lft/rgt."""
    result, queue = [], _children(name)
    while queue:
        child = queue.pop()
        if child in result:
            continue
        result.append(child)
        queue.extend(_children(child))
    return result


@on_create(DOCTYPE)
def on_create_item(doc):
    """parent_item is the current list group passed as the create parameter; 'Create group' sets is_group = 1."""
    doc.code = next_code()
    if doc.is_group is None:
        doc.is_group = 0
    doc.predefined_id = None
    doc.deletion_mark = 0
    if _get(doc, "is_group"):
        for field in GROUP_CLEARED:
            doc.set(field, None)
        return
    doc.direction = _parent_direction(_get(doc, "parent_item")) or None
    doc.cash_flow_activity = DEFAULT_ACTIVITY


@on_copy(DOCTYPE)
def on_copy_item(doc, source):
    for field in COPY_KEPT:
        doc.set(field, _get(source, field))
    doc.code = next_code()
    doc.title = f"{_get(source, 'title', '')} (копія)"
    doc.predefined_id = None
    doc.deletion_mark = 0


@on_change(DOCTYPE, "is_group")
def on_change_is_group(doc, row=None):
    """A group has neither direction nor activity."""
    if _get(doc, "is_group"):
        for field in GROUP_CLEARED:
            doc.set(field, None)


@on_change(DOCTYPE, "parent_item")
def on_change_parent_item(doc, row=None):
    """Own direction is kept; an empty one is inherited from the parent group when the parent has it."""
    if not _get(doc, "direction"):
        direction = _parent_direction(_get(doc, "parent_item"))
        if direction:
            doc.direction = direction


@on_change(DOCTYPE, "deletion_mark")
def on_change_deletion_mark(doc, row=None):
    """Marking a group with children asks to mark the descendants too; without confirmation only the group is marked."""
    if not _get(doc, "deletion_mark") or not _get(doc, "is_group"):
        return
    name = _get(doc, "name")
    if not name or not frappe.db.exists(DOCTYPE, name):
        return
    descendants = _descendants(name)
    if not descendants:
        return
    confirm("Позначити також підлеглі?")
    for child in descendants:
        frappe.db.set_value(DOCTYPE, child, "deletion_mark", 1)


def _is_saved(doc):
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists(DOCTYPE, name))


def field_state(doc, field):
    """Availability of a header field for the form: {"read_only": bool, "hidden": bool}."""
    read_only = False
    if field in ("code", "predefined_id"):
        read_only = True
    elif field == "is_group":
        read_only = _is_saved(doc)
    elif field in GROUP_CLEARED:
        read_only = bool(_get(doc, "is_group")) or (
            field in PREDEFINED_READ_ONLY and bool(_get(doc, "predefined_id"))
        )
    elif field in PREDEFINED_READ_ONLY:
        read_only = bool(_get(doc, "predefined_id"))
    return {"read_only": read_only, "hidden": field == "predefined_id"}


# ---------------------------------------------------------------- GRO-262: checks

REGISTERS = ("Cash Balance", "Payment Calendar")
# documents carrying cash_flow_item -> direction of the item they accept (None: any)
DOCUMENT_DIRECTIONS = {
    "Cash Receipt": "receipt",
    "Bank Receipt": "receipt",
    "Cash Payment": "payment",
    "Bank Payment": "payment",
    "Cash Transfer": None,
    "Card Payment": None,
    "Payment Order": "payment",
    "Payment Request": "payment",
    "Expense Report": None,
}
SETTINGS = "BeeOne Settings"
ROOT_LABEL = "Корінь"


def _has_item_field(doctype):
    return bool(frappe.db.exists("DocType", doctype)) and frappe.get_meta(doctype).has_field("cash_flow_item")


def _used_in_register(name):
    return any(
        _has_item_field(doctype) and frappe.db.exists(doctype, {"cash_flow_item": name})
        for doctype in REGISTERS
    )


def _used_in_constants(name):
    if not frappe.db.exists("DocType", SETTINGS):
        return False
    meta = frappe.get_meta(SETTINGS)
    for field in meta.get("fields"):
        if str(field.fieldname).startswith("cash_flow_item_"):
            if frappe.db.get_single_value(SETTINGS, field.fieldname) == name:
                return True
    return False


def _used_in_documents(name, direction=None):
    """Documents using the item; with `direction`, only documents whose direction differs from it."""
    for doctype, doc_direction in DOCUMENT_DIRECTIONS.items():
        if direction and (doc_direction is None or doc_direction == direction):
            continue
        if _has_item_field(doctype) and frappe.db.exists(doctype, {"cash_flow_item": name}):
            return True
    return False


def is_used(item_name):
    """Item is referenced by the registers, documents or cash_flow_item_* constants (absent DocTypes are skipped)."""
    return bool(
        _used_in_register(item_name) or _used_in_constants(item_name) or _used_in_documents(item_name)
    )


def check_item_usable(item_name, direction=None):
    """For documents: the item must be a live element whose direction suits the document direction."""
    values = frappe.db.get_value(
        DOCTYPE, item_name, ["title", "is_group", "deletion_mark", "direction"], as_dict=True
    )
    if not values:
        frappe.throw(f"Статтю руху грошових коштів „{item_name}“ не знайдено")
    title = values.title
    if values.deletion_mark:
        frappe.throw(f"Стаття „{title}“ позначена на видалення")
    if values.is_group:
        frappe.throw(f"Стаття „{title}“ є групою; виберіть елемент")
    if direction and values.direction and values.direction != direction:
        frappe.throw(f"Стаття „{title}“ має напрям, що не відповідає документу")


def parent_choice_query(doctype=None, txt="", searchfield=None, start=0, page_len=20, filters=None):
    """Choice of parent_item: groups not marked for deletion, not the item itself nor its descendants."""
    current = (filters or {}).get("name") if isinstance(filters, dict) else None
    excluded = [current, *_descendants(current)] if current else []
    conditions = {"is_group": 1, "deletion_mark": 0}
    if excluded:
        conditions["name"] = ["not in", excluded]
    rows = frappe.get_all(
        DOCTYPE,
        filters=conditions,
        or_filters=[["title", "like", f"%{txt}%"], ["code", "like", f"%{txt}%"]] if txt else None,
        fields=["name", "title"],
        order_by="code",
        limit_start=start,
        limit_page_length=page_len,
    )
    return [(row.name, row.title) for row in rows]


def _title(doc):
    return (_get(doc, "title", "") or "").strip()


def _check_code(doc):
    code = _get(doc, "code")
    if not code:
        return
    clash = frappe.db.get_value(DOCTYPE, {"code": code, "name": ["!=", _get(doc, "name", "")]}, "name")
    if clash:
        frappe.throw(f"Код {code} вже використовується")


def _check_parent(doc):
    parent = _get(doc, "parent_item")
    if not parent:
        return
    if not frappe.db.get_value(DOCTYPE, parent, "is_group"):
        frappe.throw("Батьківська стаття має бути групою")
    name = _get(doc, "name")
    if name and (parent == name or parent in _descendants(name)):
        frappe.throw("Стаття не може бути власним нащадком")


def _check_title(doc):
    title = _title(doc)
    if not title:
        frappe.throw("Не заповнено поле „Найменування“")
    parent = _get(doc, "parent_item")
    filters = {"title": title, "name": ["!=", _get(doc, "name", "")]}
    filters["parent_item"] = parent if parent else ["is", "not set"]
    if frappe.db.exists(DOCTYPE, filters):
        group = frappe.db.get_value(DOCTYPE, parent, "title") if parent else ROOT_LABEL
        frappe.throw(f"Стаття „{title}“ вже є в групі „{group}“")


def validate_item(doc):
    """Checks on save (GRO-262)."""
    _check_code(doc)
    _check_parent(doc)
    _check_title(doc)
    is_group = bool(_get(doc, "is_group"))
    direction = _get(doc, "direction") or None
    if is_group:
        if direction:
            frappe.throw("Напрям задається для елемента, а не для групи")
        # the Select default fills the activity on insert; a group has none
        doc.set("cash_flow_activity", None)

    name = _get(doc, "name")
    previous = frappe.db.get_value(
        DOCTYPE, name, ["is_group", "direction", "predefined_id"], as_dict=True
    ) if name and frappe.db.exists(DOCTYPE, name) else None
    title = _title(doc)
    if previous:
        if bool(previous.is_group) != is_group and (_children(name) or is_used(name)):
            frappe.throw("Стаття використовується; змінити ознаку групи не можна")
        direction_changed = (previous.direction or None) != direction
        if direction_changed and previous.predefined_id:
            frappe.throw(f"Напрям предвизначеної статті „{title}“ змінювати не можна")
        if direction_changed and direction and _used_in_documents(name, direction):
            frappe.throw(f"Стаття „{title}“ використана в документах іншого напряму")
    if (_get(doc, "predefined_id") or (previous and previous.predefined_id)) and _get(doc, "deletion_mark"):
        frappe.throw(_("Предвизначену статтю не можна позначити на видалення"))


def check_trash(doc):
    """Before delete: predefined and used items stay (GRO-262)."""
    if _get(doc, "predefined_id"):
        frappe.throw(_("Предвизначену статтю видаляти не можна"))
    if is_used(_get(doc, "name")):
        frappe.throw(
            f"Статтю „{_title(doc)}“ використано в документах, видалити не можна; позначте на видалення"
        )
