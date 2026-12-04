# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Card Payment: the amounts of the document (GRO-218), algorithm А6 «Очікуване зарахування».

Source: docs/гроші/операція-з-платіжною-карткою.md (Алгоритми › А6). The acquirer commission is not a part of the
document: it is withheld at the crediting, by `commission_percent` of the acquiring contract.
"""

import frappe

from beeone_app.money.amounts import CENT, _d, _round


def commission(amount, percent):
    """round(amount × percent / 100, 2), half-up."""
    return _round(_d(amount) * _d(percent) / 100, CENT)


def expected_credit(doc):
    """А6: the amount the acquirer credits to the bank account for the document, as a Decimal rounded to 0.01.

    `document_amount − round(document_amount × commission_percent / 100, 2)` when the contract has `commission_withheld`,
    else `document_amount`. Used by the report «Гроші в дорозі» and the document «Надходження на рахунок».
    """
    amount = _round(_d(doc.get("document_amount")), CENT)
    terminal = doc.get("acquiring_terminal")
    values = (
        frappe.db.get_value("Acquiring Terminal", terminal, ["commission_percent", "commission_withheld"], as_dict=True)
        if terminal
        else None
    )
    if not values or not values.commission_withheld:
        return amount
    return amount - commission(amount, values.commission_percent)
