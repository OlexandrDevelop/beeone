# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of the declaration on the property status and incomes of an individual entrepreneur on the general system:
F0100215 with the appendix Ф2 F0121415 (наказ МФУ № 859 у ред. № 119 від 26.02.2025; СКЗ: v15 for the periods from
01.01.2025, no end date). The period is the year (PERIOD_TYPE 5).

The values are those of the form HiveFirm prints (blanks/forms/_official_forms.property_income, `_declaration_values`):
the declaration — line 10 (the total, its columns 3, 6, 7), 10.11 (the net taxable income of the entrepreneur from Ф2),
10.13 (other incomes), 12 (the total annual income), 13 (the PIT liability), 20.1 (PIT to pay), 21.1 (the military levy
to pay); Ф2 — section I (one row of the main KVED: income, other expenses, the net income, and the row «УСЬОГО»),
section III (1.1, 1.2, 1.4 PIT; 2.1, 2.2, 2.3 the military levy). The marks: resident (H01), filled by the payer
himself (H03), an entrepreneur (H07), the appendix Ф2 (HD2).

The tax address of the declaration is split as the XSD wants it (HCITY, HSTREET required): the settlement is the part of
the address that starts with «м.», «місто», «с.», «смт» …, the street is the rest.
"""

import re

from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms import profit_return as common

VERSIONS = [("2025-01-01", ("F01", "002", "15"), ("F01", "214", "15"))]
SETTLEMENT = re.compile(r"^(м\.|місто|с\.|село|смт|селище|сел\.)\s*", re.IGNORECASE)


def split_address(address):
    """{HZIP, HCITY, HSTREET} of an address «Україна, 03062, місто Київ, вул. Чистяківська, 23»."""
    parts = [p.strip() for p in (address or "").split(",") if p.strip()]
    out = {}
    rest = []
    for part in parts:
        if re.fullmatch(r"\d{5}", part):
            out["HZIP"] = part
        elif part.lower() in ("україна", "ukraine"):
            continue
        elif "HCITY" not in out and SETTLEMENT.match(part):
            out["HCITY"] = part
        else:
            rest.append(part)
    if "HCITY" not in out and rest:
        out["HCITY"] = rest.pop(0)
    if rest:
        out["HSTREET"] = ", ".join(rest)
    if not out.get("HCITY") or not out.get("HSTREET"):
        raise XmlExportError(_("Податкова адреса ФОП має містити населений пункт і вулицю: {0}").format(address or ""))
    return out


def documents(doc):
    from beeone_app.tax_reporting.blanks.forms._official_forms import _declaration_values

    main_form, f2_form = common.version(doc, VERSIONS, "F0100215")
    f2, other = _declaration_values(doc)
    org = common.organization(doc)
    tin = re.sub(r"\D", "", org.rnokpp or "")
    if not re.fullmatch(r"\d{9,10}", tin):
        raise XmlExportError(_("У ФОП не вказано РНОКПП"))
    name = org.proprietor_name or org.full_name or org.title or doc.organization
    kind = common.type_mark(doc)
    year = getdate(doc.period_to).year
    amount = lambda value: round(value, 2) or None  # noqa: E731
    head = {kind: 1, "HZY": year}
    if kind == "HZU":
        head.update({"HNUM_U": int(doc.get("correction_number") or 1), "HZYP": year})

    total = f2["I9"] + other
    body = {**head, "HNAME": name, "HTIN": tin, **split_address(org.legal_address),
            **{k: v for k, v in common.contacts(org).items() if k != "HZIP"},
            "HSTI": common.tax_office_name(doc), "H01": 1, "H03": 1, "H07": 1,
            "R010G3": amount(total), "R010G6": amount(f2["1.4"]), "R010G7": amount(f2["2.3"]),
            "R01011G3": amount(f2["I9"]), "R01011G6": amount(f2["1.4"]), "R01011G7": amount(f2["2.3"]),
            "R01013G3": amount(other), "R012G3": amount(total), "R013G3": amount(f2["1.4"]),
            "R0201G3": amount(f2["1.4"]), "R0211G3": amount(f2["2.3"]),
            "HD2": 1, "HFILL": common.fill_date(doc), "HBOS": name}

    appendix = {"HTIN": tin, kind: 1, "HZY": year,
                "R01G4": amount(f2["I4"]), "R01G7": amount(f2["I7"]), "R01G9": amount(f2["I9"]),
                "R011G3": amount(f2["1.1"]), "R012G3": amount(f2["1.2"]), "R014G3": amount(f2["1.4"]),
                "R021G3": amount(f2["2.1"]), "R022G3": amount(f2["2.2"]), "R023G3": amount(f2["2.3"]), "HBOS": name}
    if kind == "HZU":
        appendix["HZYP"] = year
    code, title = common.kved(org, required=False)
    if code:
        appendix.update({"T1RXXXXG2S": {1: title}, "T1RXXXXG3S": {1: code}, "T1RXXXXG4": {1: amount(f2["I4"])},
                         "T1RXXXXG7": {1: amount(f2["I7"])}, "T1RXXXXG9": {1: amount(f2["I9"])}})
    doc.periodicity = "year"
    return [Document(*main_form, body, title=_("Декларація про майновий стан і доходи")),
            Document(*f2_form, appendix, title=_("Додаток Ф2 до декларації про майновий стан і доходи"))]
