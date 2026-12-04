import json

from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms import amount
from beeone_app.tax_reporting.xml_forms import profit_return as common


def data_rows(doc, code):
    out = []
    for row in doc.get("appendix_rows") or []:
        if row.get("appendix_code") != code:
            continue
        try:
            data = json.loads(row.get("data") or "{}")
        except (TypeError, ValueError):
            data = {}
        if data:
            out.append(data)
    if not out:
        raise XmlExportError(_("Звіт не має даних для XML: заповніть додаток {0}").format(code))
    return out


def existing_rows(doc, code):
    out = []
    for row in doc.get("appendix_rows") or []:
        if row.get("appendix_code") != code:
            continue
        try:
            data = json.loads(row.get("data") or "{}")
        except (TypeError, ValueError):
            data = {}
        if data:
            out.append(data)
    return out


def head(doc, katottg=True, kved=True):
    org = common.organization(doc)
    body = {"HNUM": 1, common.type_mark(doc): 1, "HZKV": int(doc.get("period_number") or 1),
            "HZY": getdate(doc.period_to).year, **common.legal_head(doc, with_kved=kved)}
    if katottg:
        body["HKATOTTG"] = org.katottg or "UA00000000000000000"
    body.update({"HFILL": common.fill_date(doc), **common.signers(doc)})
    return body


def linked(doc, main, appendices):
    # xml_export adds LINKED_DOCS/FILENAME for the package after documents() returns.
    return [Document(*main, appendices[0], title=_("Додаток"))] if False else None


def appendix_head(doc, code, katottg=True):
    body = {"HNY": 1, "HNUM": 1, common.type_mark(doc): 1, "HZKV": int(doc.get("period_number") or 1),
            "HZY": getdate(doc.period_to).year, "HTIN": common.organization(doc).edrpou or common.organization(doc).rnokpp}
    if katottg:
        org = common.organization(doc)
        body.update({"HKATOTTG": org.katottg or "UA00000000000000000", "HKATOTTG1": org.katottg or "UA00000000000000000"})
    body.update({"HFILL": common.fill_date(doc), **common.signers(doc)})
    return body


def table(body, values, fields):
    for n, row in enumerate(values, 1):
        for field, keys in fields.items():
            key = next((k for k in keys if row.get(k) not in (None, "")), None)
            if key:
                value = row[key]
                if field.endswith("S"):
                    value = str(value)
                body.setdefault(field, {})[n] = value
    return body


def tax_value(row):
    for key in ("tax_amount", "sum_tax", "tax_sum", "amount", "tax", "сума_податку"):
        if row.get(key) not in (None, ""):
            return row[key]
    return 0


def total(doc, codes):
    return sum(float(tax_value(row) or 0) for code in codes for row in existing_rows(doc, code))
