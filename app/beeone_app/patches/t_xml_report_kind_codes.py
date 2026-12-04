# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Patch: the form codes of the predefined Report Kinds by the official XSD of ДПС (СКЗ 1.34.0.0, 2026-11-27).

`ensure_predefined` only adds the missing kinds, so the sites keep the wrong codes found when the XML was built (excise
J0300110 is the communal tax — the excise return is J0209513; 1-ПВ S0301121; hire notice J3001005; the financial
statements J0900108 / J0900904 / J0901005 / J0901301 …). The codes and the titles of the supplied appendices are set
again; the other fields of a kind (the user's) are kept.
"""

import frappe

FIELDS = ("form_code", "form_sub", "form_version", "xsd_name")


def execute():
    from beeone_app.tax_reporting.data.report_kinds import APPENDICES, PREDEFINED

    if not frappe.db.table_exists("Report Kind"):
        return
    for row in PREDEFINED:
        name = frappe.db.get_value("Report Kind", {"code": row["code"]}, "name")
        if not name:
            continue
        values = {f: row.get(f) for f in FIELDS if f in row}
        current = frappe.db.get_value("Report Kind", name, list(values), as_dict=True) or {}
        if any((current.get(f) or None) != (v or None) for f, v in values.items()):
            frappe.db.set_value("Report Kind", name, values, update_modified=False)
        supplied = {a["appendix_code"]: a for a in APPENDICES.get(row["code"], [])}
        for child in frappe.get_all("Report Kind Appendix", {"parent": name, "parenttype": "Report Kind"},
                                    ["name", "appendix_code"]):
            a = supplied.get((child.appendix_code or "").strip())
            if a:
                frappe.db.set_value("Report Kind Appendix", child.name,
                                    {k: v for k, v in a.items() if k != "appendix_code"}, update_modified=False)
    from beeone_app.tax_reporting.data.report_kinds import ensure_appendices

    ensure_appendices()
