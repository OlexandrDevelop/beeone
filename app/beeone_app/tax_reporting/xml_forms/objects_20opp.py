# Copyright (c) 2026, HiveFirm contributors
"""XML serializer for the 20-ОПП notice (J1312006)."""

import json

from frappe import _

from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms import profit_return as common


def documents(doc):
    rows = []
    for appendix in doc.get("appendix_rows") or []:
        if appendix.get("appendix_code") != "20ОПП":
            continue
        try:
            rows.append(json.loads(appendix.get("data") or "{}"))
        except (TypeError, ValueError):
            continue
    if not rows:
        raise XmlExportError(_("Таблиця 20-ОПП порожня: додайте об'єкти"))
    body = {"HSTI": common.tax_office_name(doc), **common.legal_head(doc, with_kved=False)}
    for n, row in enumerate(rows, 1):
        values = {
            "T1RXXXXG2": int(row.get("tax_object_type") or 0),
            "T1RXXXXG3": 1,
            "T1RXXXXG4S": row.get("state") or "1",
            "T1RXXXXG5": 1,
            "T1RXXXXG6S": row.get("katottg") or "",
            "T1RXXXXG7S": row.get("address") or "",
            "T1RXXXXG8S": row.get("title") or "",
            "T1RXXXXG9S": row.get("ownership") or "",
            "T1RXXXXG10S": "",
            "T1RXXXXG11S": "",
            "T1RXXXXG12S": "",
            "T1RXXXXG13S": "",
            "T1RXXXXG14": 0,
            "T1RXXXXG15": 0,
            "T1RXXXXG16": 0,
            "T1RXXXXG17S": "",
        }
        body.update({f"{key}@{n}": value for key, value in values.items()})
    body.update({"HBOS": common.signers(doc, chief_accountant=False).get("HBOS"), "HFILL": common.fill_date(doc)})
    return [Document("J13", "120", "06", body, title=_("Повідомлення за формою № 20-ОПП"))]
