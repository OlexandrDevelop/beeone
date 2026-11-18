# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-045: Economic Activity (КВЕД) hierarchical list, item form and select form
(docs/компанія/квед.md, «Форми»)."""

import frappe

DOCTYPE = "Economic Activity"
COLUMNS = [
    {"fieldname": "code", "label": "Code"},
    {"fieldname": "title", "label": "Title"},
    {"fieldname": "is_active", "label": "Is Active"},
]
ITEM_FORM_FIELDS = ["code", "title", "is_group", "parent_kved", "is_active", "comment"]
LIMIT = 50


def get_columns():
    return COLUMNS


def get_item_form_fields():
    return ITEM_FORM_FIELDS


def _node(row):
    return {
        "name": row["name"],
        "code": row["code"],
        "title": row["title"],
        "is_group": int(row["is_group"] or 0),
        "is_active": int(row["is_active"] or 0),
        "parent_kved": row["parent_kved"],
        "expandable": int(row["is_group"] or 0),
        "inactive": not row["is_active"],
        "selectable": not row["is_group"],
    }


def _rows(filters=None, or_filters=None, limit=None):
    return frappe.get_all(
        DOCTYPE,
        filters={"deletion_mark": 0, **(filters or {})},
        or_filters=or_filters,
        fields=["name", "code", "title", "is_group", "is_active", "parent_kved"],
        limit_page_length=limit or 0,
    )


def _sorted(rows):
    return sorted(rows, key=lambda r: str(r["code"]))


@frappe.whitelist()
def get_tree(parent=None):
    """Children of a node; without a parent — the sections (letters). Inactive nodes are shown, flagged."""
    filters = {"parent_kved": parent} if parent else {"parent_kved": ["is", "not set"]}
    return [_node(r) for r in _sorted(_rows(filters))]


@frappe.whitelist()
def search(txt="", limit=LIMIT):
    """List search: code from the start, or a title substring."""
    txt = (txt or "").strip()
    if not txt:
        return []
    rows = _rows(
        or_filters=[["code", "like", f"{txt}%"], ["title", "like", f"%{txt}%"]], limit=int(limit)
    )
    return [_node(r) for r in _sorted(rows)]


@frappe.whitelist()
def select_search(txt="", limit=LIMIT):
    """Select form: exact code first, then code prefix, then title; groups are shown but not selectable."""
    txt = (txt or "").strip()
    if not txt:
        return get_tree()
    rows = _rows(
        or_filters=[["code", "like", f"{txt}%"], ["title", "like", f"%{txt}%"]], limit=int(limit)
    )

    def rank(r):
        code = str(r["code"])
        return (0 if code == txt else 1 if code.startswith(txt) else 2, code)

    return [_node(r) for r in sorted(rows, key=rank)]


@frappe.whitelist()
def select_tree(parent=None):
    """Select form tree: same nodes as the list, with the selectable flag."""
    return get_tree(parent)


def can_import():
    """The «Завантажити класифікатор» button is available to administrators only (KOM-044)."""
    user = frappe.session.user
    return user == "Administrator" or "Адміністратор" in frappe.get_roles(user)


@frappe.whitelist()
def import_button_visible():
    return int(can_import())
