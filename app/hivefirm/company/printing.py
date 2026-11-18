# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Print menu and render context (KOM-174).

Source of truth: docs/компанія/друковані-форми.md, "Алгоритм друку" (steps 1-4).
The «Не проведено» watermark and batch printing are KOM-175.
"""

import frappe
from frappe.beeone.localization import amount_in_words
from frappe.beeone.print import title_of
from frappe.beeone.qr import get_qr_code
from hivefirm.company.responsible import responsible_jinja

SETTING = "Print Form Setting"
DEFAULT_COPIES = 1
PAGE_BREAK = '<div style="page-break-after: always;"></div>'


def _settings(doctype, user):
    """(user setting, general setting) of the document type as dicts; None when absent."""
    fields = ["default_print_format", "with_signature", "copies", "print_language", "name"]

    def load(owner):
        filters = {"ref_doctype": doctype, "user": owner} if owner else {"ref_doctype": doctype, "user": ["is", "not set"]}
        rows = frappe.get_all(SETTING, filters=filters, fields=fields, limit=1)
        return rows[0] if rows else None

    return (load(user) if user else None), load(None)


def effective_setting(doctype, user=None):
    """Per-field merge: user setting -> general setting -> defaults (copies 1, no signature)."""
    user = user or frappe.session.user
    own, general = _settings(doctype, user)
    result = {
        "default_print_format": None,
        "with_signature": 0,
        "copies": DEFAULT_COPIES,
        "print_language": None,
        "batch_formats": [],
    }
    for source in (general, own):  # the user's record is applied last and wins per field
        if not source:
            continue
        for field in ("default_print_format", "print_language"):
            if source.get(field):
                result[field] = source[field]
        if source.get("copies"):
            result["copies"] = source["copies"]
        if source.get("with_signature") is not None:
            result["with_signature"] = int(source["with_signature"])
        batch = frappe.get_all(
            "Print Form Setting Format",
            filters={"parent": source["name"], "parenttype": SETTING},
            fields=["print_format", "copies"],
            order_by="idx asc",
        )
        if batch:
            result["batch_formats"] = batch
    return result


def list_formats(doctype, user=None):
    """Enabled Print Formats of the document type: the default form first, then standard, then custom, by name."""
    user = user or frappe.session.user
    rows = frappe.get_all(
        "Print Format",
        filters={"doc_type": doctype, "disabled": 0},
        fields=["name", "standard"],
        order_by="name asc",
    )
    standard = sorted(r.name for r in rows if r.standard == "Yes")
    custom = sorted(r.name for r in rows if r.standard != "Yes")
    ordered = standard + custom
    default = effective_setting(doctype, user)["default_print_format"]
    if default in ordered:
        ordered.remove(default)
        ordered.insert(0, default)
    return ordered


def _images(organization):
    values = (
        frappe.db.get_value("Organization", organization, ["signature_image", "stamp_image"], as_dict=True)
        if organization
        else None
    )
    return (values.signature_image if values else None), (values.stamp_image if values else None)


def _language(explicit, setting, print_format):
    """explicit -> setting print_language -> form default_print_language -> user language."""
    default = frappe.db.get_value("Print Format", print_format.name, "default_print_language")
    return explicit or setting.get("print_language") or default or frappe.local.lang


def render(doc, print_format, user=None, language=None, copies=None, with_signature=None):
    """HTML of the form for the document; `copies` repeats it with a page break between the repeats."""
    user = user or frappe.session.user
    if isinstance(print_format, str):
        print_format = frappe.get_doc("Print Format", print_format)
    setting = effective_setting(doc.doctype, user)
    language = _language(language, setting, print_format)
    copies = int(copies if copies is not None else setting["copies"])
    signed = int(bool(setting["with_signature"] if with_signature is None else with_signature))
    signature, stamp = _images(doc.get("organization")) if signed else (None, None)

    context = {
        "doc": doc,
        "frappe": frappe,
        "with_signature": signed,
        "copies": copies,
        "print_language": language,
        "responsible": responsible_jinja,
        "amount_in_words": lambda value, currency=None, lang=None: amount_in_words(value, currency, lang or language),
        "qr": get_qr_code,
        "title_of": title_of,
        "signature_image": signature,
        "stamp_image": stamp,
    }
    previous = frappe.local.lang
    frappe.local.lang = language
    try:
        body = frappe.render_template(print_format.html or "", context)
    finally:
        frappe.local.lang = previous
    style = f"<style>{print_format.css}</style>" if print_format.css else ""
    return PAGE_BREAK.join([style + body] * max(copies, 1))
