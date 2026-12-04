# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""VAT Payer Data Table (J1312304) XML form."""

import json

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.blanks import values
from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms import amount

C_DOC, SUB, VERSION = "J13", "123", "04"


def documents(doc):
    """Generate the XML document for VAT Payer Table."""
    org_data = _organization(doc.organization)
    signers = _signers(doc.organization)
    fill = getdate(doc.get("filed_on") or frappe.utils.today())

    # Get rows from appendix_rows
    table_rows = []
    h091 = False
    h092 = False

    for row in doc.get("appendix_rows") or []:
        if row.get("code") == "ТД":
            try:
                data = json.loads(row.get("data") or "{}")
                kved = data.get("kved", "")
                supply = data.get("supply", [])
                use = data.get("use", [])

                # Create a row for each supply code
                for idx, supply_code in enumerate(supply[:99], 1):
                    use_code = use[idx - 1] if idx <= len(use) else ""

                    table_rows.append({
                        "T1RXXXXG1S": kved,
                        "T1RXXXXG2": supply_code,
                        "T1RXXXXG3": use_code or "",
                    })
            except (json.JSONDecodeError, ValueError):
                pass

    if not table_rows:
        raise XmlExportError(_("Таблиця пусто: немає даних про товари та послуги"))

    # Set marks (H091 by default if not specified)
    h091 = True

    body = {
        "HNPDV": org_data["HNPDV"],
        "HTIN": org_data["HTIN"],
        "HNAME": org_data["HNAME"],
        "H091": h091,
        "H092": h092,
        "HKBOS": signers.get("HKBOS", ""),
        "HBOS": signers.get("HBOS", ""),
    }

    # Add table rows
    for idx, row in enumerate(table_rows, 1):
        for key, value in row.items():
            body[f"{key}@{idx}"] = value

    return [Document(C_DOC, SUB, VERSION, body, title=_("Таблиця даних платника ПДВ"))]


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
