# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2830: the tax parameters of 2025 (PSP 1 514 грн / income limit 4 240 грн, min_wage, living_wage, ЄСВ max 20 МЗП) and
the maximum base of ЄСВ = 20 minimum wages in the 2026 seed record (нарахування-зарплати.md, А5 and А7).

Additive and idempotent: missing global records are created; the 2026 ssc_max_multiplier record is corrected in place only
when it is exactly the old seed (15, its seed comment). A record changed by the user and organization records are kept and
logged; no posted document is recalculated."""

import frappe

from beeone_app.company.tax_parameters import (
    SEED_DATE,
    SEED_DATE_2025,
    SEED_RECORDS_2025,
    SSC_MAX_BASIS,
    SSC_MAX_BASIS_OLD,
    seed_general_tax_parameters,
)


def execute():
    if not frappe.db.exists("DocType", "Tax Parameter"):
        return
    seed_general_tax_parameters(SEED_RECORDS_2025, SEED_DATE_2025)
    for row in frappe.get_all(
        "Tax Parameter",
        filters={"parameter": "ssc_max_multiplier", "valid_from": SEED_DATE, "organization": ["is", "not set"]},
        fields=["name", "value", "comment"],
    ):
        if float(row.value or 0) == 15 and row.comment == SSC_MAX_BASIS_OLD:
            doc = frappe.get_doc("Tax Parameter", row.name)
            doc.update({"value": 20, "comment": SSC_MAX_BASIS})
            doc.flags.ignore_permissions = True
            doc.save()
        elif float(row.value or 0) != 20:
            frappe.logger("beeone_app").warning(
                "T-2830: preserved the user ssc_max_multiplier record %s = %s", row.name, row.value
            )
