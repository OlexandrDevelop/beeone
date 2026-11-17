# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Print Format extension: access rules and allowed Jinja names (KOM-170).

Source of truth: docs/компанія/друковані-форми.md, "Поведінка полів › Print Format".
Checks on save of the template (syntax, uniqueness) are KOM-171.
"""

import frappe

ADMIN_ROLE = "Адміністратор"
DOCTYPE = "Print Format"
# enabled interface languages (П14: Ukrainian + English translations)
LANGUAGES = ("uk", "en")
CODE_FIELDS = ("html", "css")

# the platform sandbox gives templates only these names; KOM-171 checks templates against it
ALLOWED_JINJA = frozenset({"doc", "frappe", "amount_in_words", "qr", "title_of"})


def _is_admin(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or ADMIN_ROLE in frappe.get_roles(user)


def enabled_languages():
    return [lang for lang in LANGUAGES if frappe.db.get_value("Language", lang, "enabled")]


def validate_behavior(doc, method=None):
    """Only the administrator edits html/css; the default language is an enabled one."""
    language = doc.get("default_print_language")
    if language and language not in enabled_languages():
        frappe.throw("Choose an enabled language: Ukrainian or English", frappe.ValidationError)

    if doc.flags.ignore_permissions or _is_admin():
        return
    previous = None if doc.is_new() else doc.get_doc_before_save()
    for field in CODE_FIELDS:
        old = (previous.get(field) if previous else None) or ""
        if (doc.get(field) or "") != old:
            frappe.throw("Only the administrator may change the template and styles", frappe.PermissionError)


def ensure_behavior_properties():
    """`standard` is hidden in the form (idempotent)."""
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter

    make_property_setter(DOCTYPE, "standard", "hidden", 1, "Check", validate_fields_for_doctype=False)
    frappe.clear_cache(doctype=DOCTYPE)


DOC_EVENTS = {DOCTYPE: {"validate": "hivefirm.company.print_format_ext.validate_behavior"}}
