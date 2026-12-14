# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Predefined Tax Kind elements (docs/бухоблік/податки-і-збори.md › Предвизначені елементи)."""

import frappe

# code, tax_name, account, budget_code
PREDEFINED_TAX_KINDS = [
    ("vat", "Податок на додану вартість", "641", "14010100"),
    ("income_tax", "Податок на прибуток", "641", "11021000"),
    ("pit", "Податок на доходи фізичних осіб", "641", "11010100"),
    ("military_levy", "Військовий збір", "642", "11011000"),
    ("ssc", "Єдиний соціальний внесок", "651", "71040000"),
    ("single_tax", "Єдиний податок", "641", "18050400"),
]

# T-2813: the budget code of the single tax by the kind of the organization (Organization.legal_entity_kind):
# 18050300 — legal entities, 18050400 — individual entrepreneurs (ФОП); the stored code of the Tax Kind is the ФОП one
SINGLE_TAX_BUDGET_CODES = {
    "legal_entity": "18050300",
    "individual_entrepreneur": "18050400",
}


def budget_code(tax, organization=None):
    """The budget code of the tax for the organization: the single tax by the organization kind, else the stored one.

    A code the user entered by hand (not one of SINGLE_TAX_BUDGET_CODES) is kept for every organization.
    """
    row = frappe.db.get_value("Tax Kind", tax, ["code", "budget_code"], as_dict=True)
    if not row:
        return None
    stored = row.budget_code or ""
    if row.code != "single_tax" or not organization or stored not in ("", *SINGLE_TAX_BUDGET_CODES.values()):
        return stored
    kind = frappe.db.get_value("Organization", organization, "legal_entity_kind")
    return SINGLE_TAX_BUDGET_CODES.get(kind) or stored
