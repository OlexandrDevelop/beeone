# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of the excise tax declaration: J0209513 (наказ МФУ № 14 від 23.01.2015 зі змінами № 291 від 05.06.2025, № 319
від 24.06.2025; СКЗ: v13 for the periods from 01.07.2025, no end date). The period is the month.

HiveFirm keeps no excise goods records: the lines of «Розділ Д» are entered by hand in the report (forms/excise_return.py)
and the blank (blanks/forms/excise_return.py) prints them on R500100G4 (Д1, retail sale), R500200G4 (Д2, tobacco),
R500216G4 (Д2.1, producers), R500226G4 (Д2.2, importers). A retail seller (Д1) is marked as the payer of 212.1.11
(H00G8). Not formed: the breakdown of Д1 by the codes of the territories (КАТОТТГ, table Д1.1) and the appendix 6
(J0295613, the calculation of the retail sale) — HiveFirm has neither the КАТОТТГ of the shops nor the excise sales.
"""

from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.xml_export import Document
from beeone_app.tax_reporting.xml_forms import profit_return as common

VERSIONS = [("2025-07-01", ("J02", "095", "13"))]


def documents(doc):
    from beeone_app.tax_reporting.blanks.forms import excise_return as blank

    (form,) = common.version(doc, VERSIONS, "J0209513")
    end = getdate(doc.period_to)
    rows = blank.c.rows(doc)
    values = {cell: blank.c.value(rows, code) or None for code, cell in blank.CELLS.items()}
    body = {common.type_mark(doc): 1, "HZM": end.month, "HZY": end.year,
            **common.legal_head(doc, with_kved=False)}
    if (doc.get("report_type") or "original") == "correcting":
        body.update({"HZMP": end.month, "HZYP": end.year})
    body.update({k: v for k, v in values.items() if v})
    if body.get("R500100G4"):
        body["H00G8"] = 1  # «Вид платника»: 212.1.11 — the retail seller of excise goods
    filled = common.fill_date(doc)
    body.update({**common.signers(doc), "HFILL": filled, "HDATE1": filled})
    doc.periodicity = "month"
    return [Document(*form, body, title=_("Декларація з акцизного податку"))]
