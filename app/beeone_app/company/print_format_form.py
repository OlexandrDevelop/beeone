# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Print Format form (KOM-170, FND-004).

Source of truth: docs/компанія/друковані-форми.md, "Поведінка полів › Print Format".
Access to html/css and the language choice are enforced in print_format_ext.
"""

from beeone_app.company.print_format_ext import ALLOWED_JINJA, LANGUAGES, printable_doctypes  # noqa: F401
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Print Format"
DEFAULT_LANGUAGE = "uk"
COPY_SUFFIX = " (копія)"


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _reset(doc):
    doc.disabled = 0
    doc.standard = "No"


@on_create(DOCTYPE)
def on_create_print_format(doc):
    context = _context(doc)
    filters = context.get("filters") or {}
    doc.doc_type = filters.get("doc_type") or context.get("doc_type")
    doc.name = None
    doc.html = None
    doc.css = None
    doc.default_print_language = DEFAULT_LANGUAGE
    doc.print_format_type = "Jinja"
    _reset(doc)


@on_copy(DOCTYPE)
def on_copy_print_format(doc, source):
    doc.name = (source.get("name") or "") + COPY_SUFFIX
    doc.doc_type = source.get("doc_type")
    # the code of the original is copied (for a standard form too); the copy is a custom form
    doc.html = source.get("html")
    doc.css = source.get("css")
    _reset(doc)


@on_change(DOCTYPE, "doc_type")
def on_change_doc_type(doc, row=None):
    """html is kept; fields missing in the new document type fail in the preview (platform)."""


# on_change("disabled"): no recalculation; a disabled form is left out of the "Print" menu
# by list_formats (KOM-174).


def read_only_fields(doc):
    """doc_type after the first save; name for standard forms."""
    get = doc.get if hasattr(doc, "get") else lambda key: getattr(doc, key, None)
    fields = []
    if get("name") and not get("__islocal") and not get("__unsaved_new"):
        fields.append("doc_type")
    if get("standard") == "Yes":
        fields.append("name")
    return fields


@choice(DOCTYPE, "doc_type", message="Документ «{значення}» не можна друкувати")
def doc_type_choice(doc, row=None):
    """Documents (posted or not) and catalogs that can be printed."""
    return {"name": ["in", printable_doctypes() or [""]]}


@choice(DOCTYPE, "default_print_language", message="Мова «{значення}» не увімкнена")
def default_print_language_choice(doc, row=None):
    from beeone_app.company.print_format_ext import enabled_languages

    return {"name": ["in", enabled_languages() or [""]]}
