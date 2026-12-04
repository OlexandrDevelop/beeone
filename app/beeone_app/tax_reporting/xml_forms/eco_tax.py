from frappe import _
from beeone_app.tax_reporting.xml_export import Document
from beeone_app.tax_reporting.xml_forms import _manual_declarations as m


def documents(doc):
    if not any(m.existing_rows(doc, code) for code in ("Д1", "Д2", "Д3")):
        m.data_rows(doc, "Д1")
    totals = {code: m.total(doc, (code,)) for code in ("Д1", "Д2", "Д3")}
    body = m.head(doc)
    body.update({"R041G3": m.amount(totals["Д1"]), "R042G3": m.amount(totals["Д2"]),
                 "R043G3": m.amount(totals["Д3"]), "R044G3": m.amount(sum(totals.values()))})
    out = [Document("J03", "020", "06", body, title=_("Декларація з екологічного податку"))]
    for code, sub, xsd, fields in (("Д1", "201", "J0320106.xsd", {"T1RXXXXG2S": ("pollution_code", "code")} ),
                                    ("Д2", "202", "J0320206.xsd", {"T1RXXXXG2S": ("pollution_code", "code")} ),
                                    ("Д3", "203", "J0320306.xsd", {"T1RXXXXG2S": ("pollution_code", "code")} )):
        rows = m.existing_rows(doc, code)
        if not rows:
            continue
        b = m.appendix_head(doc, code)
        b.update({"R004G5" if code == "Д1" else "R004G6" if code == "Д2" else "R004G7": 1})
        m.table(b, rows, {"T1RXXXXG2S": ("pollution_code", "code")})
        out.append(Document("J03", sub, "06", b, title=_(f"Додаток {code}")))
    return out
