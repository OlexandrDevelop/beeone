# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Addressee of a submission package: DPS or Держстат by the `recipient` of the report kind (ZVT-034).

Single source of truth: docs/звітність/подання-звітності.md (розділ «Адресат пакета»).

A statistical kind goes through the same gateway, KEP and receipts as a DPS one
(`integrations.e_reporting`); only the addressee, the form code (S-code) and the
XML (`DECLAR`) head differ. The package is built by the same `tax_xml` registry:
an unconfirmed S-code schema blocks the export like any other form.
"""

import frappe
from frappe import _

from beeone_app.tax_reporting.enums import DEFAULT_REPORT_RECIPIENT, REPORT_RECIPIENTS
from beeone_app.tax_reporting.integrations import tax_xml

RECIPIENT_DPS = DEFAULT_REPORT_RECIPIENT
RECIPIENT_STAT = "Держстат"
KIND_FIELDS = ("code", "recipient", "form_code", "form_sub", "form_version", "xsd_name")


def kind_data(report_kind):
    """Fields of a Report Kind (name or dict) used by the package."""
    if isinstance(report_kind, dict):
        return frappe._dict(report_kind)
    row = frappe.db.get_value("Report Kind", report_kind, list(KIND_FIELDS), as_dict=True)
    if not row:
        frappe.throw(_("Вид звіту „{0}“ не знайдено").format(report_kind))
    return row


def recipient_of(report_kind):
    """Addressee of the kind; an empty `recipient` means DPS (the default of the kind)."""
    recipient = kind_data(report_kind).get("recipient") or RECIPIENT_DPS
    if recipient not in REPORT_RECIPIENTS:
        frappe.throw(_("Невідомий орган подання: {0}").format(recipient))
    return recipient


def package_head(report_kind):
    """Addressee and the C_DOC / C_DOC_SUB / C_DOC_VER of the package, from the kind (S03 for `stat_labour`)."""
    kind = kind_data(report_kind)
    if not kind.get("form_code"):
        frappe.throw(_("Для виду „{0}“ не задано код форми").format(kind.get("code")))
    return {
        "recipient": recipient_of(kind),
        "c_doc": kind.form_code,
        "c_doc_sub": kind.form_sub,
        "c_doc_ver": kind.form_version,
        "xsd_name": kind.xsd_name,
    }


def build_package(report_kind, params, body, registry, schema_set):
    """DECLAR package of a report: {"recipient", "files": [(file_name, bytes)]}; the same builder for DPS and Держстат."""
    head = package_head(report_kind)
    document = {
        "c_doc": head["c_doc"], "c_doc_sub": head["c_doc_sub"], "c_doc_ver": head["c_doc_ver"],
        "params": params, "body": body,
    }
    return {"recipient": head["recipient"], "files": [tax_xml.export_document(registry, document, schema_set)]}


def journal_recipient(entry):
    """Орган подання of a journal entry: the recipient of its report kind; DPS for tax invoices and adjustments."""
    kind = entry.get("report_kind") if hasattr(entry, "get") else None
    return recipient_of(kind) if kind else RECIPIENT_DPS


def with_recipient(entries):
    """Journal rows for the page with the `recipient` column added."""
    return [{**e, "recipient": journal_recipient(e)} for e in entries]
