"""XML for J0104707 and one J0147107 appendix per controlled counterparty."""

import json

from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.xml_export import Document
from beeone_app.tax_reporting.xml_forms import amount
from beeone_app.tax_reporting.xml_forms import profit_return as common


def _rows(doc):
    out = []
    for row in doc.get("appendix_rows") or []:
        if row.get("appendix_code") in ("КО", "КО1"):
            try:
                out.append(json.loads(row.get("data") or "{}"))
            except (TypeError, ValueError):
                pass
    return out


def _main(doc, rows):
    end = getdate(doc.period_to)
    head = common.legal_head(doc, with_kved=True)
    head = {key: head[key] for key in ("HNAME", "HTIN", "HKVED", "HLOC", "HSTI")}
    values = {common.type_mark(doc): 1, "HZY": end.year, **head}
    values.update({"R03G4": amount(sum(r.get("amount") or 0 for r in rows)), "R03G5": len(rows)})
    values.update({"HFILL": common.fill_date(doc), **common.signers(doc)})
    for n, row in enumerate(rows, 1):
        values.setdefault("T1RXXXXG2S", {})[n] = row.get("counterparty") or ""
        values.setdefault("T1RXXXXG3S", {})[n] = row.get("country") or ""
        values.setdefault("T1RXXXXG4", {})[n] = 1 if row.get("kind") == "sale" else 2
        values.setdefault("T1RXXXXG5", {})[n] = amount(row.get("amount"))
    return Document("J01", "047", "07", values, title=_("Звіт про контрольовані операції"))


def _appendix(doc, row, number):
    end = getdate(doc.period_to)
    body = {common.type_mark(doc): 1, "HNUM": number, "HZY": end.year,
            "R00G1": number, "R01G1S": row.get("counterparty") or "",
            "R01G2S": row.get("country") or "", "R01G3S": 1,
            "R01G4S": row.get("kind") or "", "R01G5S": str(row.get("amount") or 0),
            "M01": 1, "R03G1": 1, "R03G2": 1, "R03G3": 1, "R03G4": 1, "R03G5": 1}
    return Document("J01", "471", "07", body, title=_("Відомості про особу, яка бере участь у контрольованих операціях"))


def documents(doc):
    rows = _rows(doc)
    return [_main(doc, rows)] + [_appendix(doc, row, n) for n, row in enumerate(rows, 1)]
