# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Counterparty Segment form (KNT-041, FND-004).

Source of truth: docs/контрагенти/сегменти-контрагентів.md, "Поведінка полів › Шапка".
Conditions are KNT-042, members KNT-044, save checks KNT-045. The marked segment leaves the
choice lists through the FND-005 filter; its automatic refresh is stopped in KNT-047.
"""

import frappe
from frappe.utils import now_datetime

from hivefirm.core.forms import confirm, on_change, on_copy, on_create, totals

DOCTYPE = "Counterparty Segment"
COPY_SUFFIX = " (копія)"
DYNAMIC = "dynamic"
STATIC = "static"
ALL = "all"
TO_STATIC_TEXT = "Умови сегмента буде очищено, склад залишиться як є. Продовжити?"
TO_DYNAMIC_TEXT = "Склад сегмента буде очищено й сформовано за умовами. Продовжити?"


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _current_user():
    return frappe.session.user


@on_create(DOCTYPE)
def on_create_segment(doc):
    doc.segment_name = None
    doc.description = None
    doc.segment_kind = DYNAMIC
    doc.combine_mode = ALL
    doc.author = _current_user()
    doc.last_refresh = None
    doc.members_count = 0
    doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_segment(doc, source):
    """Conditions are copied with the document; the members, counters and mark are not."""
    doc.segment_name = (_get(source, "segment_name", "")) + COPY_SUFFIX
    doc.description = _get(source, "description") or None
    doc.segment_kind = _get(source, "segment_kind", DYNAMIC)
    doc.combine_mode = _get(source, "combine_mode", ALL)
    doc.author = _current_user()
    doc.set("members", [])
    doc.last_refresh = None
    doc.members_count = 0
    doc.deletion_mark = 0


@on_change(DOCTYPE, "segment_name")
def on_change_segment_name(doc, row=None):
    name = doc.get("segment_name")
    if isinstance(name, str) and name != name.strip():
        doc.segment_name = name.strip()


@on_change(DOCTYPE, "segment_kind")
def on_change_segment_kind(doc, row=None):
    """Switching the kind clears the part that no longer applies, after confirmation."""
    if _get(doc, "segment_kind") == STATIC:
        confirm(TO_STATIC_TEXT, key="dynamic_to_static")
        doc.set("conditions", [])
    elif _get(doc, "segment_kind") == DYNAMIC:
        confirm(TO_DYNAMIC_TEXT, key="static_to_dynamic")
        doc.set("members", [])
        doc.members_count = 0
        doc.last_refresh = None
        doc.combine_mode = ALL


@totals(DOCTYPE)
def calc_segment_totals(doc):
    """The count of a static segment follows its members at every write; the last refresh is the write time."""
    if _get(doc, "segment_kind") != STATIC:
        return
    count = len(_get(doc, "members", []) or [])
    if count != _get(doc, "members_count", 0) or not _get(doc, "last_refresh"):
        doc.last_refresh = now_datetime()
    doc.members_count = count


def read_only_fields(doc):
    """The author and the counters are system fields; members only of a static segment are editable."""
    fields = ["author", "last_refresh", "members_count"]
    if _get(doc, "segment_kind", DYNAMIC) != STATIC:
        fields.append("members")
    return fields


def visible_fields(doc) -> set:
    """The combine mode needs a dynamic segment with several conditions; the refresh time is not for a static one."""
    kind = _get(doc, "segment_kind", DYNAMIC)
    visible = {"segment_name", "description", "segment_kind", "author", "members_count", "deletion_mark", "members"}
    if kind == DYNAMIC:
        visible |= {"conditions", "last_refresh"}
        if len(_get(doc, "conditions", []) or []) > 1:
            visible.add("combine_mode")
    return visible
