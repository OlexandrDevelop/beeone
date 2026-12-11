# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Standard Lead Stage elements (docs/crm/етапи-воронки.md, «Стандартні етапи»).

«Новий», «Виграно», «Втрачено» are predefined: Lead relies on them, so a missing one is always created.
«Кваліфікація», «Комерційна пропозиція», «Переговори» are the standard open stages between them (T-2806): they are
added only while the funnel has no open stage of its own besides «Новий», so a client's own stages are never mixed
with them.
"""

import frappe

DOCTYPE = "Lead Stage"
NEW_TITLE = "Новий"

# (title, stage_kind, sort_order, probability, color); the first open stage is «Новий» (`stage_new`)
PREDEFINED = (
    (NEW_TITLE, "open", 10, 10.0, "#9e9e9e"),
    ("Виграно", "won", 900, 100.0, "#4caf50"),
    ("Втрачено", "lost", 910, 0.0, "#f44336"),
)
# the colours are the accent, warning and violet of the BeeOne theme (--bo-accent, --bo-warning, --bo-violet)
STANDARD_OPEN = (
    ("Кваліфікація", "open", 20, 25.0, "#2f54eb"),
    ("Комерційна пропозиція", "open", 30, 50.0, "#e8590c"),
    ("Переговори", "open", 40, 75.0, "#7a5af8"),
)


def _next_code():
    numbers = [int(code) for code in frappe.get_all(DOCTYPE, pluck="code") if code and code.isdigit()]
    return str(max(numbers, default=0) + 1).zfill(9)


def _insert(title, kind, sort_order, probability, color):
    frappe.get_doc(
        {
            "doctype": DOCTYPE, "code": _next_code(), "title": title, "stage_kind": kind,
            "sort_order": sort_order, "probability": probability, "color": color,
        }
    ).insert(ignore_permissions=True)


def has_own_open_stages():
    """An open stage besides «Новий» (active or not, marked or not) means the funnel is the client's own."""
    return bool(frappe.db.count(DOCTYPE, {"stage_kind": "open", "title": ["!=", NEW_TITLE]}))


def ensure_predefined_stages():
    """Create the missing standard stages; stages that exist are kept as they are.

    `stage_won` / `stage_lost` are found by `stage_kind`, the open ones by the title. The standard open stages are
    added (each only when missing by title) only if there is no open stage besides «Новий».
    """
    add_standard = not has_own_open_stages()
    for title, kind, sort_order, probability, color in PREDEFINED:
        filters = {"title": title} if kind == "open" else {"stage_kind": kind}
        if not frappe.db.exists(DOCTYPE, filters):
            _insert(title, kind, sort_order, probability, color)
    if not add_standard:
        return
    for title, kind, sort_order, probability, color in STANDARD_OPEN:
        if not frappe.db.exists(DOCTYPE, {"title": title}):
            _insert(title, kind, sort_order, probability, color)
