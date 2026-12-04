# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Storage Bin form (SKL-003, FND-004).

Source of truth: docs/склад/комірки.md, "Поведінка полів › Шапка".
Choice restrictions and checks on save are SKL-004 (below); forms are SKL-005.
The server handlers `enforce_single_default` and `cascade_deletion_mark` are called from the controller's `on_update`,
`validate_storage_bin` from its `validate`.
"""

import frappe
from frappe import _
from frappe.utils import cint

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Storage Bin"
COPY_KEPT = ("warehouse", "parent_bin", "is_group", "comment")
BARCODE_PREFIX = "BIN-"
WAREHOUSE_TYPES = ("warehouse", "retail_store")
MAX_DEPTH = 5
BIN_REGISTERS = ("Stock In Warehouses", "Serial Numbers Stock")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _is_saved(doc):
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists(DOCTYPE, name))


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _default_warehouse():
    from beeone_app.company.settings import get_setting

    return _user_default("warehouse") or get_setting("default_warehouse")


@on_create(DOCTYPE)
def on_create_storage_bin(doc):
    context = _context(doc)
    doc.code = None
    doc.warehouse = context.get("warehouse") or _default_warehouse()
    doc.parent_bin = context.get("parent_bin") or context.get("parent")
    doc.is_group = 1 if context.get("is_group") else 0
    doc.deletion_mark = 0
    first = bool(doc.warehouse) and not frappe.db.exists(DOCTYPE, {"warehouse": doc.warehouse})
    doc.is_default = 1 if first and not doc.is_group else 0


@on_copy(DOCTYPE)
def on_copy_storage_bin(doc, source):
    for field in COPY_KEPT:
        doc.set(field, _get(source, field))
    doc.code = None
    doc.title = f"{_get(source, 'title', '')} (копія)"
    doc.barcode = None
    doc.is_default = 0
    doc.deletion_mark = 0


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    """Before the first save the group belongs to the old warehouse, so it is cleared."""
    if not _is_saved(doc):
        doc.parent_bin = None


@on_change(DOCTYPE, "is_group")
def on_change_is_group(doc, row=None):
    if cint(_get(doc, "is_group")):
        doc.barcode = None
        doc.is_default = 0


@on_change(DOCTYPE, "is_default")
def on_change_is_default(doc, row=None):
    """The mark is moved from the other bins of the warehouse on save (enforce_single_default)."""
    if cint(_get(doc, "is_default")) and cint(_get(doc, "is_group")):
        doc.is_default = 0


def enforce_single_default(doc, method=None):
    """on_update: one default bin per warehouse; the mark is removed from the others."""
    if not cint(_get(doc, "is_default")) or cint(_get(doc, "is_group")):
        return
    others = frappe.get_all(
        DOCTYPE,
        filters={"warehouse": doc.warehouse, "is_default": 1, "name": ["!=", doc.name]},
        pluck="name",
        ignore_permissions=True,
    )
    for name in others:
        frappe.db.set_value(DOCTYPE, name, "is_default", 0, update_modified=False)


def cascade_deletion_mark(doc, method=None):
    """on_update: marking a group marks all its descendants; unmarking leaves them as they are."""
    if not (cint(_get(doc, "is_group")) and cint(_get(doc, "deletion_mark"))):
        return
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    if before is not None and cint(before.get("deletion_mark")):
        return
    pending = [doc.name]
    while pending:
        children = frappe.get_all(
            DOCTYPE,
            filters={"parent_bin": ["in", pending], "deletion_mark": 0},
            pluck="name",
            ignore_permissions=True,
        )
        for name in children:
            frappe.db.set_value(DOCTYPE, name, "deletion_mark", 1, update_modified=False)
        pending = children


@frappe.whitelist()
def generate_barcode(doc):
    """Internal barcode BIN-<code>; the code is given by a save first when still empty. Not for groups."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    name = _get(doc, "name")
    bin_doc = frappe.get_doc(DOCTYPE, name) if name and frappe.db.exists(DOCTYPE, name) else frappe.get_doc(doc)
    if cint(bin_doc.is_group):
        frappe.throw(_("Для групи комірок штрихкод не створюється"))
    if not bin_doc.code:
        bin_doc.save()
    bin_doc.barcode = f"{BARCODE_PREFIX}{bin_doc.code}"
    bin_doc.save()
    return bin_doc.barcode


def field_state(doc, field):
    """Availability of a header field for the form: {"read_only": bool, "hidden": bool}."""
    read_only = False
    if field == "code":
        read_only = True
    elif field == "warehouse":
        read_only = _is_saved(doc)
    elif field == "is_group":
        read_only = _is_saved(doc)
    elif field in ("barcode", "is_default"):
        read_only = bool(cint(_get(doc, "is_group")))
    return {"read_only": read_only, "hidden": False}


def read_only_fields(doc):
    return [f for f in ("code", "warehouse", "is_group", "barcode", "is_default") if field_state(doc, f)["read_only"]]


# --- SKL-004: choice restrictions and checks on save ---


def _title_of(doctype, name):
    return (frappe.db.get_value(doctype, name, "title") if name else None) or name


def _descendants(name):
    """All descendants of a bin (any depth); cycle-safe."""
    found, pending = [], [name]
    while pending:
        children = [
            c for c in frappe.get_all(DOCTYPE, filters={"parent_bin": ["in", pending]}, pluck="name", ignore_permissions=True)
            if c != name and c not in found
        ]
        found.extend(children)
        pending = children
    return found


def _ancestors(name):
    """Chain of parents from the nearest one up; stops on a repeated name."""
    chain = []
    while name:
        name = frappe.db.get_value(DOCTYPE, name, "parent_bin")
        if not name or name in chain:
            break
        chain.append(name)
    return chain


def _depth_below(name):
    """Number of levels under a bin (0 when it has no children)."""
    levels, pending, seen = 0, [name], {name}
    while pending:
        pending = [
            c for c in frappe.get_all(DOCTYPE, filters={"parent_bin": ["in", pending]}, pluck="name", ignore_permissions=True)
            if c not in seen
        ]
        seen.update(pending)
        levels += 1 if pending else 0
    return levels


def _has_movements(name):
    return any(frappe.db.exists(register, {"bin": name}) for register in BIN_REGISTERS)


def _has_balance(name):
    """True when any item of the bin has a non-zero balance in the register Stock In Warehouses."""
    rows = frappe.db.sql(
        """select 1 from "tabStock In Warehouses" where bin = %s
        group by item, item_variant, batch having sum(qty) <> 0 limit 1""",
        (name,),
    )
    return bool(rows)


def _before(doc):
    """Stored values of the saved bin: (warehouse, is_group, deletion_mark, parent_bin) or None for a new one."""
    name = _get(doc, "name")
    if not name or not frappe.db.exists(DOCTYPE, name):
        return None
    return frappe.db.get_value(DOCTYPE, name, ["warehouse", "is_group", "deletion_mark", "parent_bin"], as_dict=True)


@choice(DOCTYPE, "warehouse", message="Склад „{значення}“ не веде адресне зберігання")
def _warehouses(doc, row=None):
    return {"unit_type": ["in", list(WAREHOUSE_TYPES)], "is_group": 0, "use_bins": 1, "deletion_mark": 0}


@choice(DOCTYPE, "parent_bin", message="Група належить іншому складу", allow_groups=True)
def _parent_bins(doc, row=None):
    filters = {"is_group": 1, "deletion_mark": 0}
    if _get(doc, "warehouse"):
        filters["warehouse"] = _get(doc, "warehouse")
    name = _get(doc, "name")
    if name and frappe.db.exists(DOCTYPE, name):
        filters["name"] = ["not in", [name, *_descendants(name)]]
    return filters


def check_code_unique(doc):
    code = _get(doc, "code")
    if not code:
        return
    filters = {"code": code}
    if _get(doc, "name") and not doc.is_new():
        filters["name"] = ["!=", doc.name]
    if frappe.db.exists(DOCTYPE, filters) or (doc.is_new() and frappe.db.exists(DOCTYPE, code)):
        frappe.throw(_("Код „{0}“ уже використовується").format(code))


def check_warehouse(doc, before):
    warehouse = _get(doc, "warehouse")
    if not warehouse:
        frappe.throw(_("Не заповнено склад комірки"))
    if before and before.warehouse == warehouse:
        return
    unit = frappe.db.get_value(
        "Business Unit", warehouse, ["title", "unit_type", "is_group", "use_bins", "deletion_mark"], as_dict=True
    )
    if not unit or unit.unit_type not in WAREHOUSE_TYPES or cint(unit.is_group) or not cint(unit.use_bins) \
            or cint(unit.deletion_mark):
        frappe.throw(_("Склад „{0}“ не веде адресне зберігання").format(unit.title if unit else warehouse))


def check_hierarchy(doc):
    parent = _get(doc, "parent_bin")
    name = _get(doc, "name")
    saved = bool(name) and bool(frappe.db.exists(DOCTYPE, name))
    levels_below = _depth_below(name) if saved else 0
    depth = 1
    if parent:
        parent_row = frappe.db.get_value(DOCTYPE, parent, ["warehouse", "is_group"], as_dict=True)
        if parent_row is None:
            frappe.throw(_("Група „{0}“ не існує").format(parent))
        if parent_row.warehouse != doc.warehouse:
            frappe.throw(_("Група належить іншому складу"))
        if parent == name or (saved and parent in _descendants(name)):
            frappe.throw(_("Циклічне підпорядкування"))
        if not cint(parent_row.is_group):
            frappe.throw(_("Комірка „{0}“ не є групою").format(_title_of(DOCTYPE, parent)))
        depth = 2 + len(_ancestors(parent))
    if depth + levels_below > MAX_DEPTH:
        frappe.throw(_("Глибина ієрархії комірок перевищує 5 рівнів"))


def check_title(doc):
    title = (_get(doc, "title") or "").strip()
    if not title:
        frappe.throw(_("Не заповнено найменування комірки"))
    if cint(_get(doc, "deletion_mark")):
        return
    filters = {"warehouse": doc.warehouse, "title": title, "deletion_mark": 0}
    if not doc.is_new():
        filters["name"] = ["!=", doc.name]
    if frappe.db.exists(DOCTYPE, filters):
        frappe.throw(_("Комірка „{0}“ уже існує на складі „{1}“").format(title, _title_of("Business Unit", doc.warehouse)))


def check_barcode_and_default(doc):
    barcode = (_get(doc, "barcode") or "").strip()
    if cint(_get(doc, "is_group")):
        if barcode:
            frappe.throw(_("Для групи комірок штрихкод не створюється"))
        if cint(_get(doc, "is_default")):
            frappe.throw(_("Основною коміркою складу не може бути група"))
    if barcode:
        filters = {"warehouse": doc.warehouse, "barcode": barcode}
        if not doc.is_new():
            filters["name"] = ["!=", doc.name]
        if frappe.db.exists(DOCTYPE, filters):
            frappe.throw(_("Штрихкод „{0}“ уже використовується").format(barcode))


def check_changes(doc, before):
    if not before:
        return
    if before.warehouse != doc.warehouse and _has_movements(doc.name):
        frappe.throw(_("Комірка використовується в документах — змінити склад неможливо"))
    if cint(before.is_group) != cint(doc.is_group) and (
        frappe.db.exists(DOCTYPE, {"parent_bin": doc.name}) or _has_movements(doc.name)
    ):
        frappe.throw(_("Змінити ознаку групи неможливо"))


def check_deletion_mark(doc, before):
    """Marking (0 -> 1) is allowed when the balance of the bin (of all descendants for a group) is zero."""
    if not cint(_get(doc, "deletion_mark")) or (before and cint(before.deletion_mark)):
        return
    if not before:
        return
    targets = [doc.name, *(_descendants(doc.name) if cint(doc.is_group) else [])]
    for name in targets:
        if _has_balance(name):
            frappe.throw(_("У комірці „{0}“ є залишки").format(_title_of(DOCTYPE, name)))


def validate_storage_bin(doc):
    """validate: all server checks of SKL-004 in the order of the document."""
    before = _before(doc)
    check_code_unique(doc)
    check_warehouse(doc, before)
    check_changes(doc, before)
    check_hierarchy(doc)
    check_title(doc)
    check_barcode_and_default(doc)
    check_deletion_mark(doc, before)
