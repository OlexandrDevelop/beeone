"""XML serializer for the manually completed MГК notice J1800103."""

import json

from frappe import _
from frappe.utils import getdate

from hivefirm.tax_reporting.xml_export import Document
from hivefirm.tax_reporting.xml_forms import profit_return as common


def documents(doc):
    end = getdate(doc.period_to)
    data = {}
    for row in doc.get("appendix_rows") or []:
        if row.get("appendix_code") in ("МГК", "MGK"):
            try:
                data.update(json.loads(row.get("data") or "{}"))
            except (TypeError, ValueError):
                pass
    body = {common.type_mark(doc): 1, "HDATE": common.fill_date(doc), "R0600G1S": data.get("group_name") or "0",
            "R0701G1S": data.get("parent_company") or "0", "R0702G1S": data.get("country") or "0",
            "R0800G1D": data.get("period_start") or end.replace(month=1, day=1),
            "R0900G1S": data.get("role") or "0", "R1000G1S": "0", "R1101G1S": "0", "R1102G1S": "0",
            "R1200G1S": "0", "R1301G1S": "0", "R1302G1S": "0", "R1401G1S": "0", "R1402G1S": "0",
            "R1500G1S": "0", "R1601G1S": "0", "R1602G1S": "0", "R1701G1S": "0", "R1702G1S": "0",
            "R1900G1S": "0", "R2000G1S": "0", "R2101G1S": "0", "R2102G1S": "0", "R2103G1S": "0",
            "R2104G1S": "0", "R2105G1S": "0", "R2106G1S": "0", "R2107G1S": "0", "R2108G1S": "0",
            "R2109G1S": "0", "R2110G1S": "0", "R2111G1S": "0", "R2112G1S": "0", "R2113G1S": "0",
            "R2201G1S": "0", "R2202G1S": "0", "R2301G1S": "0", "R2302G1S": "0", "R2401G1S": "0",
            "R2402G1S": "0", "R2501G1S": "0", "R2502G1S": "0", "R2601G1S": "0", "R2602G1S": "0",
            "R2800G1S": "0", "R2900G1S": "0", "R3001G1S": "0", "R3002G1S": "0", "R3003G1S": "0",
            "R3004G1S": "0", "R3005G1S": "0", "R3006G1S": "0", "R3007G1S": "0", "R3008G1S": "0",
            "R3009G1S": "0", "R3010G1S": "0", "R3011G1S": "0", "R3012G1S": "0", "R3013G1S": "0",
            "R3101G1S": "0", "R3102G1S": "0", "HFILL": common.fill_date(doc), **common.legal_head(doc, with_kved=True),
            **common.signers(doc)}
    return [Document("J18", "001", "03", body, title=_("Повідомлення про участь у міжнародній групі компаній"))]
