# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Print Format extension: access rules and allowed Jinja names (KOM-170).

Source of truth: docs/компанія/друковані-форми.md, "Поведінка полів › Print Format".
Checks on save (uniqueness, Jinja syntax, sandbox, default form, standard forms) are KOM-171.
"""

import frappe
from jinja2 import TemplateSyntaxError
from jinja2.nodes import Const, Getattr, Getitem, Name
from jinja2.sandbox import SandboxedEnvironment

ADMIN_ROLE = "Адміністратор"
DOCTYPE = "Print Format"
# enabled interface languages (П14: Ukrainian + English translations)
LANGUAGES = ("uk", "en")
CODE_FIELDS = ("html", "css")

# the platform sandbox gives templates only these names; KOM-171 checks templates against it
ALLOWED_JINJA = frozenset({"doc", "frappe", "amount_in_words", "qr", "title_of"})


FORBIDDEN_NAMES = frozenset({"os", "subprocess", "eval", "exec", "__import__", "sys", "open", "compile", "getattr"})
STANDARD_FIELDS = ("html", "css", "name", "doc_type")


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


def _fail(message, *args):
    frappe.throw(frappe._(message).format(*args), frappe.ValidationError)


def _forbidden_call(source):
    """Return (forbidden name, None) or (None, error line) for a Jinja source."""
    env = SandboxedEnvironment()
    try:
        tree = env.parse(source)
    except TemplateSyntaxError as exc:
        return None, exc.lineno
    for node in tree.find_all((Name, Getattr, Getitem)):
        if isinstance(node, Name):
            name = node.name
        elif isinstance(node, Getattr):
            name = node.attr
            base = node.node
            if name == "sql" and isinstance(base, Getattr) and base.attr == "db":
                return "frappe.db.sql", None
        else:
            name = node.arg.value if isinstance(node.arg, Const) and isinstance(node.arg.value, str) else ""
        if name in FORBIDDEN_NAMES or (name.startswith("__") and name.endswith("__")):
            return name, None
    return None, None


def validate_checks(doc, method=None):
    if not doc.get("doc_type"):
        _fail("Field is not filled: Document type")
    if not doc.get("name"):
        _fail("Field is not filled: Name")
    is_jinja = (doc.get("print_format_type") or "Jinja") == "Jinja"
    if is_jinja and not (doc.get("html") or "").strip():
        _fail("Field is not filled: Template")

    if doc.is_new() and frappe.db.exists("Print Format", {"doc_type": doc.doc_type, "name": doc.name}):
        _fail("Form '{0}' already exists", doc.name)

    if is_jinja:
        forbidden, line = _forbidden_call(doc.html)
        if line:
            _fail("Template error in line {0}", line)
        if forbidden:
            _fail("Template contains a forbidden call '{0}'", forbidden)

    previous = None if doc.is_new() else doc.get_doc_before_save()
    if previous and previous.get("standard") == "Yes":
        if any((doc.get(f) or "") != (previous.get(f) or "") for f in STANDARD_FIELDS):
            _fail("A standard form cannot be changed; create a copy")

    if doc.get("disabled") and _used_in_settings(doc.name):
        _fail("A default form cannot be disabled without a replacement")


def _used_in_settings(name):
    return bool(name) and frappe.db.exists("Print Form Setting", {"default_print_format": name})


def check_trash(doc, method=None):
    if doc.get("standard") == "Yes":
        _fail("A standard form cannot be changed; create a copy")
    if _used_in_settings(doc.name):
        _fail("Form '{0}' is used in print settings", doc.name)


def printable_doctypes():
    """DocTypes whose documents and catalogs may be printed (`allow_print`, when the flag exists)."""
    filters = {"istable": 0, "issingle": 0}
    if frappe.db.has_column("DocType", "allow_print"):
        filters["allow_print"] = 1
    return frappe.get_all("DocType", filters=filters, pluck="name", ignore_permissions=True)


DOC_EVENTS = {
    DOCTYPE: {
        "validate": [
            "beeone_app.company.print_format_ext.validate_checks",
            "beeone_app.company.print_format_ext.validate_behavior",
        ],
        "on_trash": "beeone_app.company.print_format_ext.check_trash",
    }
}
