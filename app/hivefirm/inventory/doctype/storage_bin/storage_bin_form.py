# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Storage Bin form (SKL-003, FND-004).

Source of truth: docs/склад/комірки.md, "Поведінка полів › Шапка".
Choice restrictions and checks on save are SKL-004; forms are SKL-005.
The server handlers `enforce_single_default` and `cascade_deletion_mark` are meant for the controller's `on_update`.
"""

import frappe
from frappe import _
from frappe.utils import cint

from hivefirm.core.forms import on_change, on_copy, on_create

DOCTYPE = "Storage Bin"
COPY_KEPT = ("warehouse", "parent_bin", "is_group", "comment")
BARCODE_PREFIX = "BIN-"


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
    from hivefirm.company.settings import get_setting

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
