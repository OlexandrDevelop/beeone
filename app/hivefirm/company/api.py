# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Whitelisted company API (KOM-155)."""

import frappe
from hivefirm.company.responsible import get_responsible


@frappe.whitelist()
def responsible_on_date(organization, kind, on_date):
    """The responsible person of the organization on the date; needs read rights."""
    frappe.has_permission("Responsible Person", "read", throw=True)
    frappe.has_permission("Organization", "read", doc=organization, throw=True)
    return get_responsible(organization, kind, on_date)


@frappe.whitelist()
def my_defaults():
    """The command «Мої налаштування» (KOM-164): opens the record of the current user, creating it on the first call."""
    from hivefirm.company.user_defaults import ensure_user_default

    user = frappe.session.user
    if user in ("Administrator", "Guest"):
        frappe.throw(frappe._("Settings are kept for named users only"), frappe.ValidationError)
    name = ensure_user_default(user)
    return frappe.get_doc("User Default", name).as_dict()


def _check_print_permission(doctype, name=None):
    frappe.has_permission(doctype, "read", doc=name, throw=True)
    frappe.has_permission(doctype, "print", doc=name, throw=True)


@frappe.whitelist()
def print_formats(doctype):
    """The «Друк» menu of the document type (KOM-174): enabled forms, the default one first."""
    from hivefirm.company.printing import effective_setting, list_formats

    _check_print_permission(doctype)
    return {"formats": list_formats(doctype), "setting": effective_setting(doctype)}


@frappe.whitelist()
def render_print(doctype, name, print_format, language=None, copies=None, with_signature=None):
    """HTML of the print form of a document for preview or PDF generation (KOM-174)."""
    from hivefirm.company.printing import render

    _check_print_permission(doctype, name)
    if frappe.db.get_value("Print Format", print_format, "doc_type") != doctype:
        frappe.throw(
            frappe._("Print form '{0}' does not belong to document '{1}'").format(print_format, doctype),
            frappe.ValidationError,
        )
    doc = frappe.get_doc(doctype, name)
    flag = None if with_signature is None else int(frappe.parse_json(with_signature) in (1, True, "1"))
    return render(doc, print_format, language=language, copies=copies, with_signature=flag)


@frappe.whitelist()
def print_batch(doctype, names, formats=None):
    """The command «Друк комплекту» (KOM-175): one PDF with the batch forms of the documents; unreadable ones are skipped."""
    from hivefirm.company.printing import batch_render

    frappe.has_permission(doctype, "read", throw=True)
    frappe.has_permission(doctype, "print", throw=True)
    names = frappe.parse_json(names) if isinstance(names, str) else names
    formats = frappe.parse_json(formats) if isinstance(formats, str) and formats else formats
    if isinstance(names, str):
        names = [names]
    for print_format in formats or []:
        if frappe.db.get_value("Print Format", print_format, "doc_type") != doctype:
            frappe.throw(
                frappe._("Print form '{0}' does not belong to document '{1}'").format(print_format, doctype),
                frappe.ValidationError,
            )
    frappe.response["filename"] = f"{doctype}.pdf"
    frappe.response["filecontent"] = batch_render(doctype, names, formats)
    frappe.response["type"] = "pdf"
