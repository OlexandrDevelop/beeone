# Copyright (c) 2026, HiveFirm contributors
"""Generator for the 20-ОПП notice (J1312006)."""

import os
import xml.etree.ElementTree as ET

import frappe
from frappe import _
from frappe.utils import getdate, today

from beeone_app.tax_reporting.forms import common as c


@frappe.whitelist()
def object_types(doctype=None, txt=None, searchfield=None, start=0, page_len=20, filters=None):
    """The current DPS object-type directory, exposed as a whitelisted link query."""
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "dps", "spr_type_object_tax.xml")
    root = ET.parse(path).getroot()
    out = []
    for node in root.iter():
        values = {child.tag.rsplit("}", 1)[-1]: (child.text or "").strip() for child in node}
        code = values.get("CODE") or values.get("KOD") or values.get("C_DOG")
        name = values.get("NAME") or values.get("NAME_UA") or values.get("NAMES")
        end = values.get("D_END")
        if not code or not name or (end and getdate(end) <= getdate(today())):
            continue
        if str(code).isdigit() and (not txt or str(txt).lower() in f"{code} {name}".lower()):
            out.append((str(code), name))
    return out[int(start or 0): int(start or 0) + int(page_len or 20)]


def _objects(filters):
    fields = ["name", "title", "unit_type", "address", "tax_object_type", "katottg", "ownership",
              "opp_registered_on", "modified", "deletion_mark"]
    return frappe.get_all("Business Unit", filters={"is_group": 0, "unit_type": ["in", ["warehouse", "retail_store", "department"]]},
                          fields=fields, order_by="title asc", limit_page_length=0)


def _eligible(row):
    if not row.address or row.deletion_mark:
        return False
    if not row.opp_registered_on:
        return True
    return bool(row.modified and getdate(row.modified) > getdate(row.opp_registered_on))


def execute(filters=None):
    filters = frappe._dict(filters or {})
    rows = []
    for row in _objects(filters):
        if not _eligible(row):
            continue
        changed = bool(row.opp_registered_on)
        rows.append({"unit": row.name, "title": row.title, "tax_object_type": row.tax_object_type or "",
                     "state": "3" if changed else "1", "number": row.name, "katottg": row.katottg or "",
                     "address": row.address or "", "ownership": row.ownership or "", "source_type": "Business Unit",
                     "source": row.name})
    return c.COLUMNS, rows


def run_controls(filters):
    checks = []
    for row in _objects(filters or {}):
        if row.deletion_mark:
            continue
        missing = []
        if not row.tax_object_type:
            missing.append("тип об'єкта")
        if not row.address:
            missing.append("адресу")
        if not row.katottg:
            missing.append("КАТОТТГ")
        if missing:
            checks.append(c.check(f"20ОПП-{row.name}", "Реквізити об'єкта 20-ОПП", False,
                                  _("Підрозділ «{0}»: не вказано {1}").format(row.title, ", ".join(missing))))
    if not checks:
        checks.append(c.check("20ОПП-1", "Реквізити об'єктів заповнено", True))
    return checks
