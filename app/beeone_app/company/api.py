# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Whitelisted company API (KOM-155)."""

import frappe
from beeone_app.company.responsible import get_responsible


@frappe.whitelist()
def responsible_on_date(organization, kind, on_date):
    """The responsible person of the organization on the date; needs read rights."""
    frappe.has_permission("Responsible Person", "read", throw=True)
    frappe.has_permission("Organization", "read", doc=organization, throw=True)
    return get_responsible(organization, kind, on_date)


@frappe.whitelist()
def my_defaults():
    """The command «Мої налаштування» (KOM-164): opens the record of the current user, creating it on the first call."""
    from beeone_app.company.user_defaults import ensure_user_default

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
    from beeone_app.company.printing import effective_setting, list_formats

    # the menu is asked for every opened form: without the print right there is simply no menu, not an error
    if not frappe.has_permission(doctype, "print"):
        return {"formats": [], "setting": None}
    _check_print_permission(doctype)
    return {"formats": list_formats(doctype), "setting": effective_setting(doctype)}


@frappe.whitelist()
def render_print(doctype, name, print_format, language=None, copies=None, with_signature=None):
    """HTML of the print form of a document for preview or PDF generation (KOM-174)."""
    from beeone_app.company.printing import render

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
    from beeone_app.company.printing import batch_render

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


def _template_error_line(error):
    """Line of the Jinja template that failed: syntax errors carry it, runtime ones sit in a '<template>' frame."""
    import traceback

    line = getattr(error, "lineno", None)
    if line:
        return line
    for frame in reversed(traceback.extract_tb(error.__traceback__)):
        if frame.filename in ("<template>", "<unknown>") or frame.filename.startswith("<template"):
            return frame.lineno
    return None


@frappe.whitelist()
def preview(print_format, docname):
    """Preview of a Print Format on any document of its type (KOM-176): HTML or {error: «Помилка шаблону у рядку N»}."""
    from beeone_app.company.printing import render

    frappe.has_permission("Print Format", "read", doc=print_format, throw=True)
    doctype = frappe.db.get_value("Print Format", print_format, "doc_type")
    if not doctype:
        frappe.throw(frappe._("Document type is not set"), frappe.ValidationError)
    frappe.has_permission(doctype, "read", doc=docname, throw=True)
    doc = frappe.get_doc(doctype, docname)
    try:
        return render(doc, print_format)
    except Exception as error:
        if isinstance(error, frappe.PermissionError):
            raise
        line = _template_error_line(error)
        message = frappe._("Template error at line {0}").format(line) if line else frappe._("Template error")
        return {"error": message}


@frappe.whitelist()
def my_print_settings():
    """The command «Мої налаштування друку» (KOM-176): own Print Form Settings and the create command."""
    user = frappe.session.user
    if user in ("Administrator", "Guest"):
        frappe.throw(frappe._("Settings are kept for named users only"), frappe.ValidationError)
    rows = frappe.get_all(
        "Print Form Setting",
        filters={"user": user},
        fields=["name", "user", "ref_doctype", "default_print_format", "copies"],
        order_by="ref_doctype asc",
    )
    return {"settings": rows, "can_create": int(bool(frappe.has_permission("Print Form Setting", "create")))}


@frappe.whitelist()
def open_print_setting(ref_doctype):
    """Own setting of the document type; created with the defaults (1 copy, no signature) when absent (KOM-176)."""
    user = frappe.session.user
    if user in ("Administrator", "Guest"):
        frappe.throw(frappe._("Settings are kept for named users only"), frappe.ValidationError)
    name = frappe.db.get_value("Print Form Setting", {"user": user, "ref_doctype": ref_doctype})
    if not name:
        doc = frappe.get_doc({"doctype": "Print Form Setting", "user": user, "ref_doctype": ref_doctype, "copies": 1})
        doc.insert()
        name = doc.name
    return frappe.get_doc("Print Form Setting", name).as_dict()


@frappe.whitelist()
def get_object_attributes(doctype, name):
    """KOM-149: kinds of the object card with the current values of its `attribute_values`."""
    from beeone_app.company.attributes import ATTRIBUTE_COLUMN, VALUES_FIELD, _existing_values, effective_attributes

    frappe.has_permission(doctype, "read", doc=name, throw=True)
    existing = _existing_values(doctype, name)
    result = effective_attributes(doctype, name, include_existing=True)
    for entry in result:
        entry["values"] = [
            {k: v for k, v in row.items() if k not in ("owner", "creation", "modified", "modified_by", "docstatus", "parent", "parenttype", "parentfield")}
            for row in existing.get(entry["attribute_kind"], [])
        ]
    return result
