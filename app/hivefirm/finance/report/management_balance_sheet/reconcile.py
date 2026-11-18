"""FIN-305 reconciliation of the management balance sheet with the registers.

Checks 20.1 <-> Stock, 10.x <-> Cash Balance, 30.x <-> Customer Settlements, 31.x <-> Supplier Settlements,
40 - 41 <-> residual value of the property statement. Tolerance 0.01.
"""

import frappe
from frappe.utils import flt, getdate

from hivefirm.finance.report.management_balance_sheet.layout import get_balances

TOLERANCE = 0.01


def _sum_accounts(balances, root, sign=1):
    """sign * (debit - credit) of the accounts of a root: the exact code or its sub-accounts."""
    return flt(
        sign * sum(v for code, v in balances.items() if code == root or code.startswith(root + ".")),
        2,
    )


def _organization_filters(organization):
    return {"organization": organization} if organization else {}


def _register_total(doctype, as_of_date, organization):
    """Sum of register records up to the date: receipts add, expenses subtract."""
    fields = ["direction", "amount"]
    if doctype.endswith("Settlements"):
        fields.append("settlement_type")
    total = 0
    for row in frappe.get_all(
        doctype,
        filters={"posting_date": ["<=", getdate(as_of_date)], **_organization_filters(organization)},
        fields=fields,
    ):
        sign = 1 if row.direction == "receipt" else -1
        if row.get("settlement_type") == "advance":
            sign = -sign  # an advance is the opposite side of the debt
        total += sign * flt(row.amount)
    return flt(total, 2)


def _asset_residual(as_of_date, organization):
    total = 0
    for row in frappe.get_all(
        "Asset Balance",
        filters={"posting_date": ["<=", getdate(as_of_date)], **_organization_filters(organization)},
        fields=["direction", "cost", "depreciation"],
    ):
        sign = 1 if row.direction == "receipt" else -1
        total += sign * (flt(row.cost) - flt(row.depreciation))
    return flt(total, 2)


def _finding(check, balance_value, register_value, **extra):
    diff = flt(abs(flt(balance_value) - flt(register_value)), 2)
    if diff <= TOLERANCE:
        return None
    return {"check": check, "balance_value": flt(balance_value, 2), "register_value": flt(register_value, 2), "diff": diff, **extra}


@frappe.whitelist()
def reconcile(as_of_date, organization=None, vat_total=0):
    """List of discrepancies {check, balance_value, register_value, diff}; empty when everything agrees.

    31.x is kept without VAT in the management accounts while the supplier register holds the debt with VAT
    (УП-ІВ-1); such a discrepancy is flagged expected_vat_diff = True when it equals vat_total.
    """
    filters = frappe._dict(as_of_date=as_of_date, organization=organization or None)
    balances = get_balances(filters)
    vat_total = flt(vat_total, 2)

    results = [
        _finding("20.1", _sum_accounts(balances, "20.1"), _register_total("Stock", as_of_date, organization)),
        _finding("10.x", _sum_accounts(balances, "10"), _register_total("Cash Balance", as_of_date, organization)),
        _finding(
            "30.x",
            _sum_accounts(balances, "30"),
            _register_total("Customer Settlements", as_of_date, organization),
        ),
    ]

    payables = _finding(
        "31.x",
        _sum_accounts(balances, "31", -1),
        _register_total("Supplier Settlements", as_of_date, organization),
    )
    if payables:
        payables["expected_vat_diff"] = bool(vat_total) and abs(payables["diff"] - abs(vat_total)) <= TOLERANCE
        results.append(payables)

    assets = flt(_sum_accounts(balances, "40") + _sum_accounts(balances, "41"), 2)  # 41 carries the credit balance
    results.append(_finding("40 − 41", assets, _asset_residual(as_of_date, organization)))
    return [r for r in results if r]
