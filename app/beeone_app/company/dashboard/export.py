# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Excel/PDF export and A4 print of the Manager Dashboard through the platform `report_export`
(docs/компанія/монітор-керівника.md, "Оформлення")."""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe import _

from beeone_app.company.dashboard import layout

FORMATS = ("xlsx", "pdf", "print")


def _number(value):
    return float(value) if isinstance(value, Decimal) else value


def _style(tone: str | None) -> dict:
    return {"color": layout.TONE_COLORS[tone]} if tone in layout.TONE_COLORS else {}


def table_model(widgets: list[dict]) -> dict:
    """One group row per widget (title, main number, caption) and its detail figures below, as the cards show them."""
    rows = []
    for widget in widgets:
        tones = layout.tones(widget)
        cells = {"title": widget["title"], "caption": widget.get("empty") or widget.get("caption")}
        if "empty" not in widget:
            cells["value"] = _number(widget.get("value"))
        rows.append(
            {"kind": "group", "level": 0, "bold": True, "cells": cells, "format": {"value": _style(tones.get("value"))}}
        )
        if widget.get("overdue"):
            rows.append(_detail(_("з них прострочено"), widget["overdue"], tones.get("overdue")))
        if widget.get("advance"):
            rows.append(_detail(_("аванси"), widget["advance"], None))
        for key, label in (("income", _("Доходи")), ("expense", _("Витрати")), ("profit", _("Прибуток"))):
            if widget.get("id") == "income_expense" and widget.get(key) is not None:
                rows.append(_detail(label, widget[key], tones.get(key)))
        if widget.get("change_percent"):
            rows.append({"kind": "item", "level": 1, "cells": {"title": _("Зміна до попереднього"), "caption": widget["change_percent"]}})
    return {
        "title": _("Монітор керівника"),
        "lines": [frappe.utils.formatdate(frappe.utils.today())],
        "columns": [
            {"key": "title", "label": _("Показник"), "kind": "label"},
            {"key": "value", "label": _("Значення"), "kind": "money"},
            {"key": "caption", "label": _("Підпис"), "kind": "text"},
        ],
        "rows": rows,
        "message": None if rows else _("Немає даних за період"),
    }


def _detail(label, value, tone) -> dict:
    return {"kind": "item", "level": 1, "cells": {"title": label, "value": _number(value)}, "format": {"value": _style(tone)}}


@frappe.whitelist()
def export_dashboard(params=None, format="xlsx", variant=None, refresh=0):
    """Excel (`xlsx`), PDF (`pdf`) or A4 portrait print form (`print`) of the visible blocks of the page; read-only."""
    from frappe.beeone import report_export
    from frappe.utils.pdf import get_pdf

    from beeone_app.company.page.manager_dashboard import manager_dashboard as page

    if format not in FORMATS:
        frappe.throw(_("Невідомий формат «{0}»").format(format))
    data = page.get_page(params, variant=variant, refresh=refresh)
    widgets = [w for block in data["blocks"] for w in block["widgets"]]
    table = table_model(widgets)
    if format == "xlsx":
        content = report_export.to_xlsx(table)
    elif format == "pdf":
        content = report_export.to_pdf(table)
    else:
        content = get_pdf(report_export.to_html(table), {"page-size": "A4", "orientation": "Portrait"})
    frappe.response["filename"] = f"manager_dashboard.{'xlsx' if format == 'xlsx' else 'pdf'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"
    return content
