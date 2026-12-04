# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Command «Позначити на видалення» (docs/адміністрування/видалення-позначених.md: «Позначка на видалення»).

The field `deletion_mark` is not edited by hand: the form command calls `set_deletion_mark`, which checks the
rights, does not mark predefined elements, cancels a submitted document first, and writes the change to the
change log. Physical deletion is done only by the processing «Видалення позначених».
"""

import frappe
from frappe import _
from frappe.utils import cint


def _is_predefined(doctype: str, name: str) -> bool:
    from beeone_app.administration.page.delete_marked_items.delete_marked_items import _is_predefined as predefined

    return predefined(doctype, name)


def _apply(doctype: str, name: str, mark: int) -> None:
    from frappe.beeone.change_log import record_change

    doc = frappe.get_doc(doctype, name)
    if cint(doc.get("deletion_mark")) == mark:
        return
    if mark and _is_predefined(doctype, name):
        frappe.throw(_("Предвизначений елемент не можна позначити на видалення"))
    if mark and doc.meta.is_submittable and doc.docstatus == 1:
        if not frappe.has_permission(doctype, "cancel", doc):
            frappe.throw(_("Немає права скасовувати проведення: {0}").format(name), frappe.PermissionError)
        doc.cancel()
        doc = frappe.get_doc(doctype, name)
    elif not frappe.has_permission(doctype, "write", doc):
        frappe.throw(_("Немає права змінювати: {0}").format(name), frappe.PermissionError)
    frappe.db.set_value(doctype, name, "deletion_mark", mark)
    record_change(doc, [{"field": "deletion_mark", "old_value": str(cint(doc.get("deletion_mark"))), "new_value": str(mark)}])


@frappe.whitelist()
def set_deletion_mark(doctype: str, name: str, mark=1, include_children=0) -> dict:
    """Mark (or unmark) a record; for a group of a hierarchical catalog optionally all its nested records."""
    meta = frappe.get_meta(doctype)
    if not meta.has_field("deletion_mark"):
        frappe.throw(_("Об'єкт „{0}“ не має позначки на видалення").format(_(doctype)))
    mark = 1 if cint(mark) else 0
    names = [name]
    if cint(include_children) and meta.has_field("is_group") and frappe.db.has_column(doctype, "lft"):
        lft, rgt = frappe.db.get_value(doctype, name, ["lft", "rgt"])
        if lft is not None:
            names += frappe.get_all(doctype, filters={"lft": (">", lft), "rgt": ("<", rgt)}, pluck="name")
    for item in names:
        _apply(doctype, item, mark)
    return {"marked": names, "mark": mark}
