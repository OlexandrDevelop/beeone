# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Універсальний документ» of M.E.Doc (docs/звітність/медове-стикування.md, «Протокол конектора v1.2»): any document of
HiveFirm with an organization goes into «Реєстр первинних документів» as the blank MULTIDOC with the PDF of its print
form attached, as «Медова стиковка» does for the documents without a blank of their own."""

import base64
import re

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.medoc_docking import MedocExportError, medoc_id
from beeone_app.tax_reporting.medoc_primary import _head, counterparty_of, organization_of

BLANK = "MULTIDOC"
AMOUNT_FIELDS = ("document_amount", "total_amount", "grand_total", "total", "amount")
DATE_FIELDS = ("posting_date", "invoice_date", "document_date", "date", "transaction_date")
NUMBER_FIELDS = ("document_number", "invoice_number", "number")
MAX_NAME = 50


def _first(doc, fields):
    return next((doc.get(f) for f in fields if doc.get(f)), None)


def _file_name(title, number):
    """The name of the attachment: «<вид> <номер>.pdf», at most 50 characters (the limit of M.E.Doc)."""
    stem = re.sub(r'[\\/:*?"<>|]+', " ", f"{title} {number}").strip()
    return f"{stem[:MAX_NAME - 4].rstrip()}.pdf"


def pdf_of(doctype, name):
    """The PDF of the default print form. In developer mode `get_url` appends the port of the dev server (:8000) to the
    public address, and wkhtmltopdf cannot load the styles of the print form from it: for this PDF the address of the
    site goes with the standard port of its scheme."""
    from frappe.utils.data import get_host_name_from_request

    conf = frappe.local.conf
    if not conf.get("developer_mode") or conf.get("http_port") or conf.get("host_name"):
        return frappe.get_print(doctype, name, as_pdf=True)
    site = frappe.local.site or ""
    public = "." in site and not site.endswith(".localhost")
    host = f"https://{site}" if public else (get_host_name_from_request() or f"http://{site}")
    conf.host_name, conf.http_port = host, 443 if host.startswith("https://") else 80
    try:
        return frappe.get_print(doctype, name, as_pdf=True)
    finally:
        conf.pop("host_name", None)
        conf.pop("http_port", None)


def payload_of(doctype, name):
    """The MULTIDOC of a document: the requisites of the sender and the recipient, the route TAB9000, the PDF."""
    doc = frappe.get_doc(doctype, name)
    if not doc.meta.has_field("organization") or not doc.get("organization"):
        raise MedocExportError(_("Документ {0} без організації не передається в M.E.Doc").format(_(doctype)))
    if doc.get("deletion_mark") or doc.docstatus == 2:
        raise MedocExportError(_("Документ позначено на вилучення або скасовано"))
    day = getdate(_first(doc, DATE_FIELDS) or doc.creation)
    number = str(_first(doc, NUMBER_FIELDS) or doc.name)
    title = _(doctype)
    org = organization_of(doc.organization)
    party = counterparty_of(doc.counterparty) if doc.meta.has_field("counterparty") and doc.get("counterparty") else None
    head = _head(frappe._dict(organization=doc.organization, posting_date=day))[0]
    email = frappe.db.get_value("Counterparty", doc.counterparty, "main_email") if party else None
    header = {k: v for k, v in {
        "DOCDATE": {"date": str(day)}, "DOC_NAME": f"{title} № {number}", "NUM": number,
        "DOCSUM": flt(_first(doc, AMOUNT_FIELDS) or 0, 2), "EMAIL": email or None, "VO_NAME": head,
        "COMMENT": (doc.get("comment") or "")[:250] or None,
        "SIDE_DEPT_K": (party or {}).get("branch") or None, "SIDE_EDRPOU_K": (party or {}).get("code") or None,
        "SIDE_SHORTNAME_K": (party or {}).get("name") or None,
    }.items() if v is not None}
    route = [{"DOCROUTE_POSITION": 0, "DOCROUTE_EDRPOU": org.code, "DOCROUTE_NAME": org.name}]
    if party:
        route.append({k: v for k, v in {"DOCROUTE_POSITION": 1, "DOCROUTE_EDRPOU": party.code,
                                        "DOCROUTE_NAME": party.name, "DOCROUTE_DEPT": party.branch or None,
                                        "DOCROUTE_INN": party.inn or None}.items() if v is not None})
    pdf = pdf_of(doctype, name)
    return {"doctype": doctype, "name": name, "id": medoc_id(doctype, f"{name}/universal"), "blank": BLANK,
            "kind": "primary", "period": str(day.replace(day=1)), "period_type": 0, "number": number,
            "date": str(day), "edrpou": org.code,
            "steps": [{"dataset": "", "rows": [header]}, {"dataset": "TAB9000", "rows": route}],
            "attachments": [{"name": _file_name(title, number), "content": base64.b64encode(pdf).decode("ascii")}]}
