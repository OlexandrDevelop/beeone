"""Dossier section «Сегменти» (KNT-056): segments that contain the counterparty, by name."""

import frappe

from beeone_app.counterparties import dossier, enums
from beeone_app.counterparties.dossier_sections._common import column

SECTION_ID = "segments"


def build(filters):
    names = frappe.get_all(
        "Counterparty Segment Member",
        filters={"counterparty": filters.get("counterparty"), "parenttype": "Counterparty Segment"},
        pluck="parent",
    )
    segments = (
        frappe.get_all(
            "Counterparty Segment",
            filters={"name": ["in", list(set(names))], "deletion_mark": 0},
            fields=["name", "segment_name", "segment_kind", "last_refresh"],
            order_by="segment_name asc",
        )
        if names
        else []
    )
    rows = [
        {
            "sg_name": segment.name,
            "sg_name_title": segment.segment_name,
            "sg_kind": enums.label("segment_kind", segment.segment_kind) if segment.segment_kind else "",
            "sg_refresh": segment.last_refresh,
        }
        for segment in segments
    ]
    return {
        "id": SECTION_ID,
        "title": dossier.SECTION_TITLES[SECTION_ID],
        "columns": [
            column("sg_name", "Сегмент", "Link"),
            column("sg_kind", "Вид"),
            column("sg_refresh", "Склад оновлено", "Datetime"),
        ],
        "rows": rows,
    }


dossier.SECTION_BUILDERS[SECTION_ID] = build
