# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Economic Activity (КВЕД) form (KOM-042, FND-004, FND-005).

Source of truth: docs/компанія/квед.md, "Поведінка полів" and "Форми".
Checks on save (code format, uniqueness, group/class, deletion mark of a used code) are KOM-043;
loading of the classifier is KOM-044.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_copy, on_create

DOCTYPE = "Economic Activity"
COPY_KEPT = ("title", "is_group", "parent_kved", "comment")
LINK_LIMIT = 20


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


@on_create(DOCTYPE)
def on_create_economic_activity(doc):
    doc.is_group = 0
    doc.is_active = 1
    doc.deletion_mark = 0
    parent = _context(doc).get("parent")
    # the current tree node is taken as the parent only when it is a group
    if parent and frappe.db.get_value(DOCTYPE, parent, "is_group"):
        doc.parent_kved = parent
    else:
        doc.parent_kved = None


@on_copy(DOCTYPE)
def on_copy_economic_activity(doc, source):
    for field in COPY_KEPT:
        doc.set(field, _get(source, field))
    doc.code = None
    doc.is_active = 1
    doc.deletion_mark = 0


@choice(DOCTYPE, "parent_kved", allow_groups=True)
def parent_kved_choice(doc, row=None):
    """Only groups not marked for deletion; not the element itself and not its descendants."""
    filters = {"is_group": 1, "deletion_mark": 0}
    name = _get(doc, "name")
    if name and frappe.db.exists(DOCTYPE, name):
        lft, rgt = frappe.db.get_value(DOCTYPE, name, ["lft", "rgt"]) or (None, None)
        excluded = [name]
        if lft and rgt:
            excluded += frappe.get_all(
                DOCTYPE, filters={"lft": [">", lft], "rgt": ["<", rgt]}, pluck="name"
            )
        else:
            excluded += frappe.get_all(DOCTYPE, filters={"parent_kved": name}, pluck="name")
        filters["name"] = ["not in", excluded]
    return filters


def is_from_classifier(doc):
    """Element created by the classifier load (KOM-044 marks it; a manual entry is not marked)."""
    flags = _get(doc, "flags", None) or {}
    return bool(_get(doc, "from_classifier") or flags.get("from_classifier"))


def _is_used(name):
    from beeone_app.company.utils import is_used

    return bool(name) and is_used(DOCTYPE, name)


def read_only_fields(doc):
    fields = []
    name = _get(doc, "name")
    saved = bool(name) and frappe.db.exists(DOCTYPE, name)
    if saved and _is_used(name):
        fields.append("code")
    if saved:
        fields.append("is_group")
    if is_from_classifier(doc):
        fields.append("is_active")
    if "Адміністратор" not in frappe.get_roles(frappe.session.user):
        fields.append("deletion_mark")
    return fields


def get_link_data(txt=None, limit=LINK_LIMIT):
    """Select form: active classes only; a code match (exact first, then prefix) goes before the title match."""
    txt = (txt or "").strip()
    base = {"is_group": 0, "is_active": 1, "deletion_mark": 0}
    fields = ["name", "code", "title"]
    if not txt:
        rows = frappe.get_all(DOCTYPE, filters=base, fields=fields, order_by="code asc", limit=limit)
    else:
        rows = frappe.get_all(
            DOCTYPE, filters={**base, "code": txt}, fields=fields, limit=limit
        )
        seen = {row["name"] for row in rows}
        for extra in (
            {"code": ["like", f"{txt}%"]},
            {"title": ["like", f"%{txt}%"]},
        ):
            for row in frappe.get_all(
                DOCTYPE, filters={**base, **extra}, fields=fields, order_by="code asc", limit=limit
            ):
                if row["name"] not in seen:
                    seen.add(row["name"])
                    rows.append(row)
    return [
        {**row, "value": row["name"], "description": row["title"], "label": f"{row['code']} {row['title']}"}
        for row in rows[:limit]
    ]
