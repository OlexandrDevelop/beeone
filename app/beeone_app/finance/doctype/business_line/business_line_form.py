# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Business Line form (FIN-451, FND-004).

Source of truth: docs/фінанси/напрями-діяльності.md, "Поведінка полів › Шапка".
Code assignment is in BusinessLine.autoname (first save); the checks on save are FIN-452.
No "on change" handlers: the docs have none for any field.
"""

import frappe

from beeone_app.core.forms import on_copy, on_create

DOCTYPE = "Business Line"
DELETION_MARK_ROLES = ("Бухгалтер-обліковець", "Керівник", "Адміністратор")


@on_create(DOCTYPE)
def on_create_business_line(doc):
    doc.title = ""
    doc.is_overhead = 0
    doc.comment = ""
    doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_business_line(doc, source):
    doc.title = (source.get("title") or "") + " (копія)"
    doc.code = None
    doc.predefined_id = None
    # docs: is_overhead on copy is "ні" for every element
    doc.is_overhead = 0
    doc.comment = source.get("comment")
    doc.deletion_mark = 0


def read_only_fields(doc):
    """The code and the predefined id are always read-only; the flag is locked for predefined elements."""
    fields = ["code", "predefined_id"]
    if doc.get("predefined_id"):
        fields.append("is_overhead")
    if not set(DELETION_MARK_ROLES) & set(frappe.get_roles()):
        fields.append("deletion_mark")
    return fields
