# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3039: the single tax rates, income limits, ЄСВ rate and the military levy of the single tax payers for 2025
(tax_parameters.SEED_RECORDS_2025), so the 2025 declaration of a sole proprietor is counted. Additive and idempotent:
an existing record of the date is never overwritten."""

import frappe

from beeone_app.company.tax_parameters import SEED_DATE_2025, SEED_RECORDS_2025, seed_general_tax_parameters


def execute():
    if frappe.db.exists("DocType", "Tax Parameter"):
        seed_general_tax_parameters(SEED_RECORDS_2025, SEED_DATE_2025)
