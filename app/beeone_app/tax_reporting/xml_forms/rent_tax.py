from frappe import _
from beeone_app.tax_reporting.xml_export import Document
from beeone_app.tax_reporting.xml_forms import _manual_declarations as m


def documents(doc):
    if not any(m.existing_rows(doc, code) for code in ("Д1", "Д5")):
        m.data_rows(doc, "Д1")
    d1, d5 = m.total(doc, ("Д1",)), m.total(doc, ("Д5",))
    body = m.head(doc)
    body.update({"R04G3": m.amount(d1 + d5), "R041G3": m.amount(d1), "R042G3": m.amount(d5)})
    out = [Document("J08", "001", "08", body, title=_("Декларація з рентної плати"))]
    for code, sub in (("Д1", "101"), ("Д5", "105")):
        rows = m.existing_rows(doc, code)
        if not rows:
            continue
        b = m.appendix_head(doc, code)
        if code == "Д1":
            b.update({"R0615G3": 1})
        else:
            b.update({"R06G3S": "1"})
        m.table(b, rows, {"T1RXXXXG2S": ("object", "title", "pollution_code", "code"),
                          "T1RXXXXG3": ("tax_amount", "amount", "tax")})
        out.append(Document("J08", sub, "08", b, title=_(f"Додаток {code}")))
    return out
