# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print menu and render context (KOM-174).

Source of truth: docs/компанія/друковані-форми.md, "Алгоритм друку" (steps 1-4).
The «Не проведено» watermark and batch printing are KOM-175 (steps 4-5).
"""

import frappe
from frappe.beeone.localization import amount_in_words
from frappe.beeone.print import title_of
from frappe.beeone.qr import get_qr_code
from beeone_app.company.responsible import responsible_jinja

SETTING = "Print Form Setting"
DEFAULT_COPIES = 1
WATERMARK_DRAFT = "Не проведено"
WATERMARK_CANCELLED = "Скасовано"
WATERMARK_STYLE = (
    "position:fixed;top:40%;left:0;width:100%;text-align:center;transform:rotate(-35deg);"
    "font-size:90px;font-weight:bold;color:rgba(200,0,0,0.15);z-index:-1;pointer-events:none;"
)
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
    """Per-field merge: user setting -> general setting -> defaults (copies 1, no signature).

    If default_print_format is disabled, replace it with the main (1С) format.
    """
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

    # If default_print_format is disabled, use main format instead
    if result["default_print_format"]:
        disabled = frappe.db.get_value("Print Format", result["default_print_format"], "disabled")
        if disabled:
            result["default_print_format"] = main_format(doctype)

    return result


ONEC_SUFFIX = " (1С)"


def is_enabled(name):
    """The print form exists and is not disabled on the site."""
    return bool(name) and frappe.db.get_value("Print Format", name, "disabled") == 0


def enabled_format(name, doctype):
    """The form a command prints by its fixed name; disabled on the site — the main form of the document type."""
    return name if is_enabled(name) else (main_format(doctype) or name)


def main_format(doctype):
    """The main print form of the document type: declared by the apps (hook `print_main_formats`), else the default form of
    the DocType, else the enabled «… (1С)» form of the document (docs/компанія/друковані-форми-1с.md, T-3064), else None.
    A form disabled on the site is never the main one."""
    for path in frappe.get_hooks("print_main_formats") or []:
        found = frappe.get_attr(path)() if isinstance(path, str) else path
        if isinstance(found, dict) and is_enabled(found.get(doctype)):
            return found[doctype]
    default = frappe.get_meta(doctype).default_print_format
    if is_enabled(default):
        return default
    onec = frappe.get_all(
        "Print Format",
        filters={"doc_type": doctype, "standard": "Yes", "disabled": 0, "name": ["like", f"%{ONEC_SUFFIX}"]},
        order_by="name asc",
        pluck="name",
        limit=1,
    )
    return onec[0] if onec else None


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
    main = main_format(doctype)
    if main in ordered:
        ordered.remove(main)
        ordered.insert(0, main)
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


def watermark_text(doc):
    """«Не проведено» for a draft, «Скасовано» for a cancelled document that is posted; None otherwise."""
    if not frappe.get_meta(doc.doctype).is_submittable:
        return None
    return {0: WATERMARK_DRAFT, 2: WATERMARK_CANCELLED}.get(int(doc.get("docstatus") or 0))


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
    mark = watermark_text(doc)
    if mark:
        body = f'<div class="beeone-watermark" style="{WATERMARK_STYLE}">{mark}</div>' + body
    return PAGE_BREAK.join([style + body] * max(copies, 1))


def _can_print(doctype, name):
    return bool(
        frappe.db.exists(doctype, name)
        and frappe.has_permission(doctype, "read", doc=name)
        and frappe.has_permission(doctype, "print", doc=name)
    )


def _batch_plan(doctype, formats, user):
    """[(print format, copies)]: explicit formats (one copy each), else batch_formats, else the default form."""
    if formats:
        return [(name, 1) for name in formats]
    setting = effective_setting(doctype, user)
    if setting["batch_formats"]:
        return [(row["print_format"], int(row["copies"] or 1)) for row in setting["batch_formats"]]
    default = setting["default_print_format"] or next(iter(list_formats(doctype, user)), None)
    return [(default, int(setting["copies"]))] if default else []


def batch_render(doctype, names, formats=None, user=None):
    """One PDF with every form of every document. A failing or unreadable document is skipped and logged."""
    from frappe.utils.pdf import get_pdf
    from pypdf import PdfWriter

    user = user or frappe.session.user
    plan = _batch_plan(doctype, formats, user)
    if not plan:
        frappe.throw(frappe._("No print forms for document type '{0}'").format(doctype), frappe.ValidationError)
    output = PdfWriter()
    printed = 0
    for name in names:
        try:
            if not _can_print(doctype, name):
                frappe.log_error(title="Batch print skipped", message=f"{doctype} {name}: no read/print permission")
                continue
            doc = frappe.get_doc(doctype, name)
            html = PAGE_BREAK.join(render(doc, fmt, user=user, copies=copies) for fmt, copies in plan)
            get_pdf(html, output=output)
            printed += 1
        except Exception:
            frappe.log_error(title="Batch print skipped", message=f"{doctype} {name}\n{frappe.get_traceback()}")
    if not printed:
        frappe.throw(frappe._("Nothing to print"), frappe.ValidationError)
    import io

    buffer = io.BytesIO()
    output.write(buffer)
    return buffer.getvalue()
