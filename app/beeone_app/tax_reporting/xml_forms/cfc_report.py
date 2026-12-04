"""XML serializer for the manually completed CFC report J0108701."""

import json

from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.xml_export import Document
from beeone_app.tax_reporting.xml_forms import profit_return as common


def documents(doc):
    end = getdate(doc.period_to)
    data = {}
    for row in doc.get("appendix_rows") or []:
        if row.get("appendix_code") in ("КІК", "CFC"):
            try:
                data.update(json.loads(row.get("data") or "{}"))
            except (TypeError, ValueError):
                pass
    head = common.legal_head(doc, with_kved=False)
    head = {key: head[key] for key in ("HNAME", "HTIN", "HSTI")}
    body = {common.type_mark(doc): 1, "HZY": end.year, "HZYP": end.year, **head, "H01": 1,
            "R008G1S": data.get("cfc") or "0", "R009G1S": data.get("country") or "0",
            "R0101G1D": common.fill_date(doc), "R0102G1D": common.fill_date(doc), "R011G1": 1,
            "R0121G1S": "0", "R0122G1S": "DE", "R0131G1S": "0", "R0132G1S": "0",
            "H03": 1, "R015G1S": "0", "R016G1S": "0", "R0171G1": 1, "R0172G1": 1,
            "R0173G1": 1, "R0181G1": data.get("share") or 0, "R0182G1": 0, "R0183G1": 0,
            "R021G1S": "ABC", "R0211G1S": "0", "R0212G1": 0, "R022G1": 0, "R023G1": data.get("profit") or 0,
            "R024G1": 0, "R0251G3": 0, "R0253G3": 0, "R026G1": 0, "R030G1": 0,
            "HD35": 1, "HD36": 1, "HD37": 1, "HD38": 1, "HD39": 1,
            "HFILL": common.fill_date(doc), **common.signers(doc)}
    return [Document("J01", "087", "01", body, title=_("Звіт про контрольовані іноземні компанії"))]
