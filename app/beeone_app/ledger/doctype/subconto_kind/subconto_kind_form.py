# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from frappe import _

import frappe

from beeone_app.core.choice import choice, multichoice
from beeone_app.core.forms import on_change, on_copy, on_create


@on_create("Subconto Kind")
def create_kind(doc):
    doc.name = None
    doc.is_predefined = 0


@on_copy("Subconto Kind")
def copy_kind(doc, source):
    doc.name = None
    doc.kind_name = (source.get("kind_name") or "") + _(" (копія)")
    doc.is_predefined = 0


@on_change("Subconto Kind", "is_dynamic")
def change_dynamic(doc, row=None):
    if int(doc.get("is_dynamic") or 0):
        doc.reference_doctype = None
    else:
        doc.allowed_doctypes = None


@choice("Subconto Kind", "reference_doctype")
def reference_choices(doc, row=None):
    return {"istable": 0, "issingle": 0}


@multichoice("Subconto Kind", "allowed_doctypes")
def allowed_doctype_choices():
    return frappe.get_all("DocType", filters={"istable": 0, "issingle": 0}, pluck="name", order_by="name")
