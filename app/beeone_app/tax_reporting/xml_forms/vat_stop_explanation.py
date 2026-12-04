# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""VAT Stop Explanation (J1312603) XML form."""

import json

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.blanks import values
from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms import amount

C_DOC, SUB, VERSION = "J13", "126", "03"


def documents(doc):
    """Generate the XML document for VAT Stop Explanation."""
    org_data = _organization(doc.organization)
    signers = _signers(doc.organization)
    fill = getdate(doc.get("filed_on") or frappe.utils.today())

    body = {
        "HDATE": fill,
        "HNUM": doc.get("name", ""),
        "HTIN": org_data["HTIN"],
        "HNAME": org_data["HNAME"],
        "HSTI": frappe.db.get_value("Reporting Setting", {"organization": doc.organization, "disabled": 0},
                                     "tax_office_name") or doc.get("tax_office_code", ""),
        "H01": True,
        "H02": False,
        "HKBOS": signers.get("HKBOS", ""),
        "HBOS": signers.get("HBOS", ""),
        "HFILL": fill,
    }

    # Add explanation text from the report
    # The user enters this in the report UI
    explanation = doc.get("custom_explanation") or ""
    if explanation:
        body["R01G1S"] = explanation

    # Add table rows from appendix_rows with code "ДОК"
    row_idx = 1
    for row in doc.get("appendix_rows") or []:
        if row.get("code") == "ДОК":
            # Row format: name, date, number for suspended document
            body[f"T1RXXXXG2D@{row_idx}"] = getdate(row.get("date")) if row.get("date") else fill
            body[f"T1RXXXXG31@{row_idx}"] = row.get("number") or ""
            body[f"T1RXXXXG32@{row_idx}"] = amount(row.get("value") or 0)
            row_idx += 1

    if row_idx == 1:
        raise XmlExportError(_("Таблиця пусто: немає даних про зупинену ПН"))

    return [Document(C_DOC, SUB, VERSION, body, title=_("Повідомлення про пояснення щодо зупиненої ПН/РК"))]


def _organization(organization):
    """Get organization data."""
    org = frappe.db.get_value("Organization", organization,
                              ["full_name", "title", "edrpou", "rnokpp", "vat_number"],
                              as_dict=True) or {}
    return {
        "HNAME": org.get("full_name") or org.get("title") or organization,
        "HTIN": org.get("edrpou") or org.get("rnokpp"),
        "HNPDV": org.get("vat_number"),
    }


def _signers(organization):
    """Get signer data."""
    head, head_tin = values._person(organization, "head")
    return {"HBOS": head, "HKBOS": head_tin}
