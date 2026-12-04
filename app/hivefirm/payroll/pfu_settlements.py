# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Settlements with the Pension Fund for the sick leaves (T-2596): the reimbursement received by the bank, the state of
the claim it pays, the recognition of the PFU payment in the bank statement.

Source of truth: docs/гроші/надходження-на-рахунок.md (kind «Відшкодування від ПФУ», field `sick_leave`, А7),
docs/гроші/обмін-з-банком.md (step 3.4), docs/зарплата/звіт-розрахунки-з-пфу.md.
The receipt posts НР-9 Дт 311 Кт 377 (ledger/postings/money_bank.py); the benefit is accrued Дт 377 Кт 661 (ЗП-1).
"""

import re

import frappe
from frappe import _
from frappe.utils import flt, getdate

KIND = "pfu_reimbursement"
RECEIPT = "Bank Receipt"
SICK_LEAVE = "Sick Leave"
# ЄДРПОУ of the Pension Fund of Ukraine; the regional main departments are recognized by `pfu_counterparty`
PFU_EDRPOU = ("00035323",)
PFU_NAME = re.compile(r"пенсійн\w*\s+фонд|\bПФУ\b|\bПФ\s+України\b", re.IGNORECASE)
# a shorter number of an ЕЛН is not looked for in the purpose: it would match a part of another number
ELN_MIN_LENGTH = 6


def pfu_counterparty(organization):
    return frappe.db.get_value("Organization", organization, "pfu_counterparty") if organization else None


# ---------------------------------------------------------------- the received amount and the state of the claim


def received(sick_leave, date_to=None, date_from=None):
    """Σ of the posted «Відшкодування від ПФУ» receipts of the sick leave (dates inclusive)."""
    conditions, values = ["docstatus = 1", "operation_kind = %s", "sick_leave = %s"], [KIND, sick_leave]
    if date_from:
        conditions.append("posting_date >= %s")
        values.append(getdate(date_from))
    if date_to:
        conditions.append("posting_date <= %s")
        values.append(getdate(date_to))
    found = frappe.db.sql(
        f"select coalesce(sum(document_amount), 0), max(posting_date) from `tabBank Receipt` where {' and '.join(conditions)}",
        values,
    )
    return round(flt(found[0][0]), 2), found[0][1]


def update_claim(sick_leave):
    """А7: the received amount covers `fund_amount` — «Оплачено ПФУ» on the date of the last receipt; a claim marked paid
    whose receipts no longer cover it goes back to «Подано» / «Подати»."""
    if not sick_leave or not frappe.db.exists(SICK_LEAVE, sick_leave):
        return
    claim = frappe.db.get_value(SICK_LEAVE, sick_leave, ["docstatus", "fund_amount", "pfu_status", "pfu_filed_on"], as_dict=True)
    if claim.docstatus != 1:
        return
    amount, last_date = received(sick_leave)
    if flt(claim.fund_amount) > 0 and amount >= round(flt(claim.fund_amount), 2):
        values = {"pfu_status": "paid", "pfu_paid_on": last_date}
    elif claim.pfu_status == "paid":
        values = {"pfu_status": "filed" if claim.pfu_filed_on else "to_file", "pfu_paid_on": None}
    else:
        return
    frappe.db.set_value(SICK_LEAVE, sick_leave, values, update_modified=False)


def check_receipt(doc):
    """The sick leave of a «Відшкодування від ПФУ» receipt is a posted claim of the organization with days of the fund;
    more than the claim received is a warning only."""
    if doc.get("operation_kind") != KIND or not doc.get("sick_leave"):
        return
    claim = frappe.db.get_value(SICK_LEAVE, doc.sick_leave, ["docstatus", "organization", "fund_days", "fund_amount"], as_dict=True)
    if not claim or claim.docstatus != 1 or claim.organization != doc.get("organization") or (claim.fund_days or 0) <= 0:
        frappe.throw(_("Лікарняний {0} не є заявою-розрахунком ПФУ організації").format(doc.sick_leave))
    others = frappe.db.sql(
        """select coalesce(sum(document_amount), 0) from `tabBank Receipt`
        where docstatus = 1 and operation_kind = %s and sick_leave = %s and name != %s""",
        (KIND, doc.sick_leave, doc.name or ""),
    )[0][0]
    if round(flt(others) + flt(doc.get("document_amount")), 2) > round(flt(claim.fund_amount), 2):
        frappe.msgprint(_("Отримано від ПФУ більше, ніж сума заяви {0}").format(doc.sick_leave), indicator="orange")


def outstanding(sick_leave):
    """The amount of the claim not received yet (not below 0)."""
    fund = flt(frappe.db.get_value(SICK_LEAVE, sick_leave, "fund_amount"))
    return max(round(fund - received(sick_leave)[0], 2), 0)


def sick_leave_choice(doc, row=None):
    """The posted sick leaves of the organization with days of the fund."""
    return {"organization": doc.get("organization") or "", "docstatus": 1, "fund_days": [">", 0]}


def on_change_sick_leave(doc, row=None):
    if doc.get("sick_leave") and flt(doc.get("document_amount")) <= 0:
        doc.document_amount = outstanding(doc.sick_leave)


# ---------------------------------------------------------------- recognition of the bank statement (step 3.4)


def _code(line, counterparty):
    code = (line.get("counterparty_code") or "").strip()
    if not code and counterparty:
        code = frappe.db.get_value("Counterparty", counterparty, "edrpou") or ""
    return code


def is_pfu_payment(line, counterparty, organization):
    """An incoming line from the Pension Fund: the payer is `pfu_counterparty` of the organization, has the ЄДРПОУ of the
    fund or of `pfu_counterparty`, or is named so."""
    if flt(line.get("amount")) <= 0:
        return False
    own = pfu_counterparty(organization)
    if own and counterparty == own:
        return True
    code = _code(line, counterparty)
    codes = set(PFU_EDRPOU)
    if own:
        codes.add(frappe.db.get_value("Counterparty", own, "edrpou") or "")
    if code and code in codes:
        return True
    names = [line.get("counterparty_name") or ""]
    if counterparty:
        names.append(frappe.db.get_value("Counterparty", counterparty, "counterparty_name") or "")
    return any(PFU_NAME.search(name) for name in names)


def find_claim(line, organization):
    """The sick leave paid by the line: by the number of the ЕЛН in the purpose, else the only filed claim of the
    organization whose outstanding amount is the amount of the line."""
    if not organization:
        return None
    claims = frappe.get_all(
        SICK_LEAVE,
        filters={"organization": organization, "docstatus": 1, "fund_days": [">", 0]},
        fields=["name", "certificate_number", "pfu_status"],
    )
    purpose = re.sub(r"\s+", "", line.get("payment_purpose") or "")
    by_number = [
        c.name for c in claims
        if len((c.certificate_number or "").strip()) >= ELN_MIN_LENGTH and re.sub(r"\s+", "", c.certificate_number) in purpose
    ]
    if len(by_number) == 1:
        return by_number[0]
    amount = round(abs(flt(line.get("amount"))), 2)
    by_amount = [c.name for c in claims if c.pfu_status in ("filed", "to_file") and outstanding(c.name) == amount]
    return by_amount[0] if len(by_amount) == 1 else None


# ---------------------------------------------------------------- the account 377 of the fund (the report)


def ledger_counterparties(organization):
    """The subconto «Контрагенти» of 377 that belong to the fund: `pfu_counterparty`, the payers of the posted
    reimbursements and the empty one (ЗП-1 posted without `pfu_counterparty`)."""
    found = set(
        frappe.get_all(RECEIPT, filters={"organization": organization, "docstatus": 1, "operation_kind": KIND}, pluck="counterparty")
    )
    own = pfu_counterparty(organization)
    if own:
        found.add(own)
    found.add(None)
    return {value or None for value in found}
