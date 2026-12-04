import json

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.forms.local_taxes import amount, months_in_year, objects
from beeone_app.tax_reporting.xml_export import Document
from beeone_app.tax_reporting.xml_forms import profit_return as common


def _groups(doc, kind):
    rows = objects(frappe._dict(organization=doc.organization), kind)
    return {key: value for key in sorted({r.katottg for r in rows}) for value in [key]}


def _head(doc, katottg, include_katottg=True):
    mark = common.type_mark(doc)
    body = {"HNY": 1, **({"HPZ": 1} if doc.report_kind == "land_tax" else {}), mark: 1, "HZY": getdate(doc.period_to).year, **common.legal_head(doc, with_kved=False)}
    if doc.report_kind == "transport_tax":
        body.update({"HJ": 1})
    if include_katottg:
        body["HKATOTTG"] = katottg
    body.update({**common.signers(doc, head_required=False), "HFILL": common.fill_date(doc)})
    return body


def _rows(doc, kind, katottg):
    return [r for r in objects(frappe._dict(organization=doc.organization), kind) if r.katottg == katottg]


def _normalize(body):
    """Use the XML writer's table representation while keeping row construction readable."""
    out = {}
    for key, value in body.items():
        if "@" in key:
            name, number = key.rsplit("@", 1)
            out.setdefault(name, {})[int(number)] = value
        else:
            out[key] = value
    return out


def land_documents(doc):
    out = []
    for katottg in _groups(doc, "land"):
        own, rent = [r for r in _rows(doc, "land", katottg) if r.land_right != "rent"], [r for r in _rows(doc, "land", katottg) if r.land_right == "rent"]
        body = _head(doc, katottg)
        for i, row in enumerate(own, 1):
            body.update({f"T1RXXXXG2S@{i}": f"{i:02d}.00", f"T1RXXXXG4S@{i}": row.title, f"T1RXXXXG6S@{i}": row.cadastral_number, f"T1RXXXXG7@{i}": row.area_ha, f"T1RXXXXG8@{i}": months_in_year(row, getdate(doc.period_to).year), f"T1RXXXXG9S@{i}": row.cadastral_number, f"T1RXXXXG12@{i}": row.rate_percent, f"T1RXXXXG17@{i}": amount(row, getdate(doc.period_to).year)})
        body.update({"R01G12": sum(amount(r, getdate(doc.period_to).year) for r in own)})
        if rent:
            for i, row in enumerate(rent, 1):
                body.update({f"T2RXXXXG2S@{i}": str(i), f"T2RXXXXG4S@{i}": row.title, f"T2RXXXXG6S@{i}": row.cadastral_number, f"T2RXXXXG7D@{i}": row.area_ha, f"T2RXXXXG13@{i}": amount(row, getdate(doc.period_to).year)})
            body["R02G13"] = sum(amount(r, getdate(doc.period_to).year) for r in rent)
        out.append(Document("J06", "020", "08", _normalize(body), title=_("Декларація з плати за землю")))
    return out


def real_estate_documents(doc):
    out = []
    for katottg in _groups(doc, "real_estate"):
        rows = _rows(doc, "real_estate", katottg)
        year = getdate(doc.period_to).year
        main = Document("J03", "021", "08", _normalize({**_head(doc, katottg, False), "R07G1": sum(amount(r, year) for r in rows)}), title=_("Декларація з податку на нерухоме майно"))
        org = common.organization(doc)
        appendix = {"HNY": 1, "HNUM": 1, "HZY": year, "HKATOTTG": katottg, "HTIN": org.edrpou or org.rnokpp, "R03G2": year}
        for i, row in enumerate(rows, 1):
            appendix.update({f"T1RXXXXG2@{i}": 1000 + i, f"T1RXXXXG3S@{i}": katottg, f"T1RXXXXG4S@{i}": row.title, f"T1RXXXXG9@{i}": row.area_m2, f"T1RXXXXG10@{i}": row.rate_min_wage_percent, f"T1RXXXXG26@{i}": amount(row, year)})
        out.extend([main, Document("J03", "122", "08", _normalize(appendix), title=_("Додаток Д2 (нежитлова нерухомість)"))])
    return out


def transport_documents(doc):
    out = []
    for katottg in _groups(doc, "vehicle"):
        rows = [r for r in _rows(doc, "vehicle", katottg) if amount(r, getdate(doc.period_to).year)]
        body = _head(doc, katottg)
        year = getdate(doc.period_to).year
        for i, row in enumerate(rows, 1):
            body.update({f"T1RXXXXG2S@{i}": str(i), f"T1RXXXXG3S@{i}": row.title, f"T1RXXXXG4S@{i}": row.vehicle_model, f"T1RXXXXG6@{i}": 1, f"T1RXXXXG7@{i}": 1, f"T1RXXXXG10@{i}": 25000, f"T1RXXXXG14@{i}": amount(row, year)})
        body["R002G14"] = sum(amount(r, year) for r in rows)
        out.append(Document("J03", "036", "04", _normalize(body), title=_("Декларація з транспортного податку")))
    return out


def documents(doc):
    if doc.report_kind == "land_tax":
        return land_documents(doc)
    if doc.report_kind == "real_estate_tax":
        return real_estate_documents(doc)
    return transport_documents(doc)
