from frappe import _
from beeone_app.tax_reporting.xml_export import Document
from beeone_app.tax_reporting.xml_forms import _manual_declarations as m


def documents(doc):
    rows = m.data_rows(doc, "Д")
    total = sum(float(m.tax_value(row) or 0) for row in rows)
    body = m.head(doc)
    body.pop("HNUM", None)
    body.pop("HKATOTTG", None)
    body.update({"HNY": 1, "R09G3": int(sum(float(row.get("nights") or row.get("nights_count") or 0) for row in rows)),
                 "R010G1D": m.common.fill_date(doc)})
    out = [Document("J03", "035", "07", body, title=_("Декларація з туристичного збору"))]
    b = m.appendix_head(doc, "Д", katottg=True)
    for key in ("HZ", "HZN", "HZU", "HKATOTTG1", "HFILL", "HBOS", "HKBOS", "HBUH", "HKBUH"):
        b.pop(key, None)
    b.update({"R03G3": 1, "R03G9": 0, "R03G12": 0, "R03G13": m.amount(total)})
    m.table(b, rows, {"T1RXXXXG2S": ("place", "residence", "title"), "T1RXXXXG3": ("nights", "nights_count"),
                      "T1RXXXXG13": ("tax_amount", "amount", "tax")})
    out.append(Document("J03", "135", "07", b, title=_("Додаток Д")))
    return out
