# Copyright (c) 2026, HiveFirm contributors
"""XML serializer for the quarterly tax-benefits report (J0201406)."""

import json

from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms import amount
from beeone_app.tax_reporting.xml_forms import profit_return as common


def documents(doc):
    rows = []
    for appendix in doc.get("appendix_rows") or []:
        if appendix.get("appendix_code") != "ПП":
            continue
        try:
            rows.append(json.loads(appendix.get("data") or "{}"))
        except (TypeError, ValueError):
            continue
    if not rows:
        raise XmlExportError(_("Звіт про пільги порожній: немає звільнених операцій"))
    body = {"HZY": getdate(doc.period_to).year,
            "HZKV": int(doc.period_number or 1), **common.legal_head(doc, with_kved=False)}
    for n, row in enumerate(rows, 1):
        body.update({f"T1RXXXXG1@{n}": int(row.get("benefit_code") or 0),
                     f"T1RXXXXG2S@{n}": row.get("item_name") or "",
                     f"T1RXXXXG3@{n}": amount(row.get("benefit") or 0),
                     f"T1RXXXXG5@{n}": amount(row.get("base") or 0)})
    body.update({"HFILL": common.fill_date(doc), **common.signers(doc)})
    return [Document("J02", "014", "06", body, title=_("Звіт про суми податкових пільг"))]
