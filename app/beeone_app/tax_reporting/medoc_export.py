# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Вивантаження в M.E.Doc» (docs/звітність/вивантаження-medoc.md): the XML files of ДПС for the import into M.E.Doc
(«Файл → Імпорт»), of one document (the command of its form) or of a package for a period (the page
`medoc-export`, the mass action of the lists). Both go through `collect`: the same generators, file names and
encoding (windows-1251) as «Сформувати XML»; every file is checked again by the XSD of its form before it is given.

- Податкова накладна — `erpn.invoice_xml` (J1201016 / F1201016), folder «Податкові накладні/»;
- Розрахунок коригування — `erpn.adjustment_xml` (J1201216 / F1201216), folder «Розрахунки коригування/»;
- Регламентований звіт — `xml_export.report_packages` (the main form and its appendices), folder
  «Звітність/<код форми>/».

A document with an error is left out of the zip and listed with its error. Every export of a document is written to
«MEDoc Export Log» (the date and the user): «Лише нові» leaves out the documents exported before. The generators
are not changed here.
"""

import base64
import io
import json
import os
import zipfile
from functools import lru_cache

import frappe
from frappe import _
from frappe.utils import cint, flt, formatdate, getdate, now_datetime

INVOICE, ADJUSTMENT, REPORT = "Tax Invoice", "Tax Invoice Adjustment", "Regulated Report"
DOCTYPES = (INVOICE, ADJUSTMENT, REPORT)
LOG = "MEDoc Export Log"
FOLDERS = {INVOICE: "Податкові накладні", ADJUSTMENT: "Розрахунки коригування", REPORT: "Звітність"}
TITLES = {INVOICE: "Податкова накладна", ADJUSTMENT: "Розрахунок коригування", REPORT: "Регламентований звіт"}
# the groups of the page: (doctype, Держстат) — the reports of Держстат have their own check box
GROUPS = ("invoices", "adjustments", "reports", "statistics")
STATISTICS = "Держстат"
# «Готовий або новіші» (decision D2): checked onwards; a draft, a filled and an outdated report are not ready
READY = ("checked", "signed", "sent", "accepted", "rejected")


class MedocExportError(frappe.ValidationError):
    pass


# ---------------------------------------------------------------- the files of a document


def xsd_dirs():
    app = frappe.get_app_path("beeone_app")
    return (os.path.join(app, "tax_reporting", "xsd"), os.path.join(app, "vat", "integrations", "xsd"))


@lru_cache(maxsize=128)
def _validator(xsd_name):
    from lxml import etree

    for folder in xsd_dirs():
        path = os.path.join(folder, xsd_name)
        if os.path.isfile(path):
            return etree.XMLSchema(etree.parse(path))
    raise MedocExportError(_("Схеми ДПС {0} немає в HiveFirm").format(xsd_name))


def check_xsd(file_name, data):
    """The file is windows-1251 and valid against the XSD it names (noNamespaceSchemaLocation)."""
    from lxml import etree

    try:
        data.decode("cp1251")
        root = etree.fromstring(data)
    except (UnicodeDecodeError, etree.XMLSyntaxError) as exc:
        raise MedocExportError(_("Файл {0} не є XML ДПС у windows-1251: {1}").format(file_name, exc)) from None
    xsd_name = root.get("{http://www.w3.org/2001/XMLSchema-instance}noNamespaceSchemaLocation")
    if root.tag != "DECLAR" or not xsd_name:
        raise MedocExportError(_("Файл {0} не є документом DECLAR зі схемою ДПС").format(file_name))
    validator = _validator(xsd_name)
    if not validator.validate(root):
        error = validator.error_log.last_error
        raise MedocExportError(_("XML не відповідає схемі ДПС {0}: {1}").format(
            xsd_name, f"{error.message} (рядок {error.line})" if error is not None else ""))
    return xsd_name


def form_code(data):
    """C_DOC + C_DOC_SUB + C_DOC_VER of a file (J0200126): the folder of the report in the package."""
    from lxml import etree

    head = etree.fromstring(data).find("DECLARHEAD")
    return "".join((head.findtext("C_DOC") or "", head.findtext("C_DOC_SUB") or "",
                    f"{cint(head.findtext('C_DOC_VER')):02d}"))


def document_files(doctype, name):
    """[(file name, XML)] of one document by the generator of its form, each file checked by its XSD."""
    if doctype == INVOICE:
        from beeone_app.vat.integrations import erpn

        files = [erpn.invoice_xml(name)]
    elif doctype == ADJUSTMENT:
        from beeone_app.vat.integrations import erpn

        files = [erpn.adjustment_xml(name)]
    elif doctype == REPORT:
        from beeone_app.tax_reporting import xml_export

        if frappe.db.get_value(REPORT, name, "report_kind") not in xml_kinds():
            raise MedocExportError(_("Для виду цього звіту XML ДПС не формується"))
        files = [item for package in xml_export.report_packages(name) for item in package]
    else:
        raise MedocExportError(_("Документ {0} не вивантажується в M.E.Doc").format(_(doctype)))
    for file_name, data in files:
        check_xsd(file_name, data)
    return files


def folder_of(doctype, files):
    if doctype == REPORT:
        return f"{FOLDERS[REPORT]}/{form_code(files[0][1])}"
    return FOLDERS[doctype]


def collect(items):
    """The one export of a document and of a package: [{doctype, name, files, folder} | {doctype, name, error}].

    An error of a generator or of the XSD is kept as the text of the document; nothing is raised and the messages
    of the failed generators are not shown to the user as pop-ups."""
    out = []
    messages = list(getattr(frappe.local, "message_log", None) or [])
    for doctype, name in items:
        try:
            files = document_files(doctype, name)
            out.append({"doctype": doctype, "name": name, "files": files, "folder": folder_of(doctype, files)})
        except Exception as exc:  # noqa: BLE001 — any failure of a generator is the error of this document
            if not isinstance(exc, frappe.ValidationError):
                frappe.log_error(title=f"M.E.Doc: {doctype} {name}")
            out.append({"doctype": doctype, "name": name, "error": _error_text(exc)})
    frappe.local.message_log = messages
    return out


def _error_text(exc):
    text = str(exc) or exc.__class__.__name__
    try:
        text = json.loads(text).get("message", text) if text.startswith("{") else text
    except (ValueError, AttributeError):
        pass
    return frappe.utils.strip_html(text)


def zip_of(results, folders=True):
    buffer, seen = io.BytesIO(), set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for result in results:
            for file_name, data in result.get("files") or []:
                path = f"{result['folder']}/{file_name}" if folders else file_name
                if path in seen:
                    continue
                seen.add(path)
                archive.writestr(path, data)
    return buffer.getvalue()


# ---------------------------------------------------------------- the marks


def mark(doctype, name, mode, file_name=None):
    log = frappe.get_doc({
        "doctype": LOG, "reference_doctype": doctype, "reference_name": name,
        "organization": frappe.db.get_value(doctype, name, "organization"),
        "exported_at": now_datetime(), "exported_by": frappe.session.user, "mode": mode,
        "file_name": (file_name or "")[:255],
    })
    log.insert(ignore_permissions=True)
    return log


def last_exports(items):
    """{(doctype, name): {exported_at, exported_by}} — the last export of each document."""
    out = {}
    by_doctype = {}
    for doctype, name in items:
        by_doctype.setdefault(doctype, []).append(name)
    for doctype, names in by_doctype.items():
        for row in frappe.get_all(LOG, filters={"reference_doctype": doctype, "reference_name": ["in", names]},
                                  fields=["reference_name", "exported_at", "exported_by"], order_by="exported_at asc"):
            out[(doctype, row.reference_name)] = {"exported_at": row.exported_at, "exported_by": row.exported_by}
    return out


@frappe.whitelist()
def last_export(doctype, name):
    """«Вивантажено в M.E.Doc <дата>» of a form."""
    if doctype not in DOCTYPES:
        return None
    frappe.get_doc(doctype, name).check_permission("read")
    found = last_exports([(doctype, name)]).get((doctype, name))
    if not found:
        return None
    return {"exported_at": str(found["exported_at"]), "exported_by": found["exported_by"],
            "user_name": frappe.utils.get_fullname(found["exported_by"])}


# ---------------------------------------------------------------- the commands


def _items(items):
    items = frappe.parse_json(items) if isinstance(items, str) else items
    out = []
    for item in items or []:
        doctype, name = (item.get("doctype"), item.get("name")) if isinstance(item, dict) else item
        if doctype not in DOCTYPES:
            frappe.throw(_("Документ {0} не вивантажується в M.E.Doc").format(_(doctype)))
        if (doctype, name) not in out:
            out.append((doctype, name))
    return out


def _check_permission(doctype, name):
    frappe.get_doc(doctype, name).check_permission("read")


@frappe.whitelist()
def export_document(doctype, name):
    """«Вивантажити в M.E.Doc» of a form: one XML, or a zip of the report with its appendices; an error is shown,
    no file is given."""
    if doctype not in DOCTYPES:
        frappe.throw(_("Документ {0} не вивантажується в M.E.Doc").format(_(doctype)))
    _check_permission(doctype, name)
    result = collect([(doctype, name)])[0]
    if result.get("error"):
        frappe.throw(result["error"], MedocExportError, title=_("Вивантаження в M.E.Doc"))
    files = result["files"]
    if len(files) == 1:
        file_name, content = files[0]
    else:
        file_name, content = files[0][0].replace(".xml", ".zip"), zip_of([result], folders=False)
    log = mark(doctype, name, "document", file_name)
    return {"file_name": file_name, "content": base64.b64encode(content).decode("ascii"),
            "exported_at": str(log.exported_at)}


@frappe.whitelist(methods=["POST"])
def export(items, only_new=0):
    """The package of the page and of the lists: one zip with the folders of the kinds; the documents with an error
    are listed, not packed; «Лише нові» leaves out the documents exported before."""
    items = _items(items)
    for doctype, name in items:
        _check_permission(doctype, name)
    skipped = []
    if cint(only_new):
        exported = last_exports(items)
        skipped = [{"doctype": d, "name": n} for d, n in items if (d, n) in exported]
        items = [(d, n) for d, n in items if (d, n) not in exported]
    results = collect(items)
    done = [r for r in results if not r.get("error")]
    errors = [{"doctype": r["doctype"], "name": r["name"], "title": _title(r["doctype"], r["name"]),
               "error": r["error"]} for r in results if r.get("error")]
    out = {"documents": len(done), "files": sum(len(r["files"]) for r in done), "errors": errors,
           "skipped": skipped, "file_name": None, "content": None}
    if done:
        out["file_name"] = f"M.E.Doc {now_datetime().strftime('%Y-%m-%d %H-%M')}.zip"
        out["content"] = base64.b64encode(zip_of(done)).decode("ascii")
        for result in done:
            mark(result["doctype"], result["name"], "package", out["file_name"])
    return out


def _title(doctype, name):
    if doctype == INVOICE:
        number = frappe.db.get_value(INVOICE, name, "invoice_number")
    elif doctype == ADJUSTMENT:
        number = frappe.db.get_value(ADJUSTMENT, name, "adjustment_number")
    else:
        kind = frappe.db.get_value(REPORT, name, "report_kind")
        number = frappe.db.get_value("Report Kind", kind, "title") or kind
    return f"{TITLES[doctype]} {number or name}"


# ---------------------------------------------------------------- the page


@lru_cache(maxsize=1)
def _form_modules():
    folder = os.path.join(frappe.get_app_path("beeone_app"), "tax_reporting", "xml_forms")
    out = set()
    for file_name in os.listdir(folder):
        name = file_name[:-3]
        if not file_name.endswith(".py") or name.startswith("_"):
            continue
        try:
            module = frappe.get_module(f"beeone_app.tax_reporting.xml_forms.{name}")
        except ImportError:
            continue
        if callable(getattr(module, "documents", None)):
            out.add(name)
    return frozenset(out)


def xml_kinds():
    """The report kinds that have an XML of ДПС (a form module with `documents`)."""
    return {k for k in frappe.get_all("Report Kind", pluck="name") if k in _form_modules()}


@frappe.whitelist()
def defaults():
    """The organization the user chose last in a report (as in the reports), the previous month."""
    from beeone_app.company.report_organization import last_organizations, main_organization

    organization = next(iter(last_organizations()), None) or main_organization()
    if not organization:
        organization = (frappe.get_list("Organization", pluck="name", limit=1) or [None])[0]
    start = frappe.utils.add_months(getdate().replace(day=1), -1)
    return {"organization": organization, "date_from": str(start),
            "date_to": str(frappe.utils.get_last_day(start))}


def documents_of_period(organization, date_from, date_to, groups, ready_only=1):
    """[(doctype, name)] of the period by the groups: the posted tax invoices and adjustments by the date of making,
    the regulated reports with an XML whose period ends in the period."""
    groups = set(groups)
    out = []
    if "invoices" in groups:
        out += [(INVOICE, n) for n in frappe.get_all(INVOICE, filters={
            "organization": organization, "docstatus": 1, "invoice_date": ["between", [date_from, date_to]]},
            pluck="name", order_by="invoice_date asc, invoice_number asc")]
    if "adjustments" in groups:
        out += [(ADJUSTMENT, n) for n in frappe.get_all(ADJUSTMENT, filters={
            "organization": organization, "docstatus": 1, "adjustment_date": ["between", [date_from, date_to]]},
            pluck="name", order_by="adjustment_date asc, adjustment_number asc")]
    if groups & {"reports", "statistics"}:
        recipients = {k.name: k.recipient for k in frappe.get_all("Report Kind", fields=["name", "recipient"])}
        kinds = [k for k in xml_kinds()
                 if ("statistics" if recipients.get(k) == STATISTICS else "reports") in groups]
        filters = {"organization": organization, "docstatus": ["<", 2], "report_kind": ["in", kinds or [""]],
                   "period_to": ["between", [date_from, date_to]]}
        if cint(ready_only):
            filters["status"] = ["in", READY]
        out += [(REPORT, n) for n in frappe.get_all(REPORT, filters=filters, pluck="name",
                                                     order_by="period_to asc, report_kind asc")]
    return out


def _row(doctype, name):
    if doctype == INVOICE:
        doc = frappe.db.get_value(INVOICE, name, ["invoice_number", "invoice_date", "counterparty", "buyer_name",
                                                  "total_amount"], as_dict=True)
        party = doc.buyer_name or (doc.counterparty and frappe.db.get_value("Counterparty", doc.counterparty,
                                                                             "counterparty_name")) or doc.counterparty
        return {"number": doc.invoice_number, "date": str(doc.invoice_date or ""), "party": party,
                "amount": flt(doc.total_amount)}
    if doctype == ADJUSTMENT:
        doc = frappe.db.get_value(ADJUSTMENT, name, ["adjustment_number", "adjustment_date", "counterparty",
                                                     "delta_base", "delta_vat"], as_dict=True)
        party = doc.counterparty and (frappe.db.get_value("Counterparty", doc.counterparty, "counterparty_name") or doc.counterparty)
        return {"number": doc.adjustment_number, "date": str(doc.adjustment_date or ""), "party": party,
                "amount": flt(doc.delta_base) + flt(doc.delta_vat)}
    doc = frappe.db.get_value(REPORT, name, ["report_kind", "posting_date", "period_from", "period_to", "status",
                                             "amount_to_pay"], as_dict=True)
    return {"number": frappe.db.get_value("Report Kind", doc.report_kind, "title") or doc.report_kind,
            "date": str(doc.posting_date or ""),
            "party": f"{formatdate(doc.period_from)} — {formatdate(doc.period_to)}",
            "amount": flt(doc.amount_to_pay), "report_status": doc.status}


@frappe.whitelist()
def preview(organization, date_from, date_to, groups=None, ready_only=1):
    """The rows of the page: type, number or kind, date, counterparty or period, amount and the state —
    ok / the error of the XML or the XSD / exported before (with the date)."""
    if not organization:
        frappe.throw(_("Виберіть організацію"))
    frappe.has_permission("Organization", doc=organization, throw=True)
    from beeone_app.company.report_organization import remember

    remember([organization])
    groups = frappe.parse_json(groups) if isinstance(groups, str) else (groups or GROUPS)
    items = [(d, n) for d, n in documents_of_period(organization, getdate(date_from), getdate(date_to), groups,
                                                    ready_only)
             if frappe.has_permission(d, "read", doc=n)]
    exported = last_exports(items)
    rows = []
    for result in collect(items):
        key = (result["doctype"], result["name"])
        last = exported.get(key)
        rows.append({
            "doctype": result["doctype"], "name": result["name"], "type": TITLES[result["doctype"]],
            **_row(*key),
            "state": "error" if result.get("error") else ("exported" if last else "ok"),
            "error": result.get("error"),
            "folder": result.get("folder"),
            "files": [f for f, _data in result.get("files") or []],
            "exported_at": str(last["exported_at"]) if last else None,
            "exported_by": last["exported_by"] if last else None,
        })
    return {"rows": rows}
