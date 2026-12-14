# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Movements of «Розрахунки з бюджетом» (Budget Settlement) written by Regulated Report and SSC Self Calculation (T-2263).

Sources of truth: docs/звітність/регламентований-звіт.md and docs/звітність/есв-фоп-за-себе.md («Рухи по регістрах»),
docs/звітність/регістр-розрахунки-з-бюджетом.md («Хто пишуть»). Both documents write a receipt (`accrued`, positive);
the register has no balance control.
"""

import frappe
from frappe.utils import flt, getdate

BUDGET_SETTLEMENT = "Budget Settlement"

# `Report Kind.code` -> the charges its «до сплати» row accrues (docs: «Вид розрахунку»)
SINGLE_AMOUNT_KINDS = {
    "vat_return": "vat",
    "profit_return": "income_tax",
    "ep_fop": "single_tax",
    "ep_llc": "single_tax",
}
# «Декларація про майновий стан»: the rows «ПДФО до доплати» (10) and «ВЗ до доплати» (11)
PROPERTY_KIND = "property_income_return"
EP_FOP_KIND = "ep_fop"
PROPERTY_ROWS = {"10": "pit", "11": "military_levy"}
# statuses «≥ Заповнено» that keep the accrual (a rejected or outdated report is not accrued)
ACCRUING_STATUSES = ("filled", "checked", "signed", "sent", "accepted")
# statuses after which the unposting is forbidden: «Звіт подано: створіть уточнюючий»
SUBMITTED_STATUSES = ("sent", "accepted")


def ensure_movement_registers(doctype=None):
    from beeone_app.purchases.purchase_documents_movements import _declare

    for name in (doctype,) if doctype else ("Regulated Report", "SSC Self Calculation"):
        _declare(name, [BUDGET_SETTLEMENT])


def accrual(doc, charge_kind, tax_period, amount, deadline, line_no):
    return {
        "organization": doc.organization,
        "charge_kind": charge_kind,
        "tax_period": getdate(tax_period),
        "source_document_type": doc.doctype,
        "source_document": doc.name,
        "accrued": flt(amount, 2),
        "payment_deadline": deadline,
        "direction": "receipt",
        "line_no": line_no,
    }


def ep3_levy(doc):
    """The military levy of the 3rd group single tax payer: the line R025G3 of the declaration (only above zero)."""
    from beeone_app.tax_reporting.xml_forms.ep_fop import groups_of, military_levy

    groups = groups_of(doc)
    if 3 not in groups:
        return []
    return [("military_levy", flt(military_levy(doc, groups).get("R025G3")))]


def report_rows(doc):
    """Receipts of the Regulated Report: one per charge with an amount to pay above zero."""
    if doc.get("status") not in ACCRUING_STATUSES:
        return []
    code = frappe.db.get_value("Report Kind", doc.report_kind, "code")
    period = doc.get("period_from")
    deadline = doc.get("payment_deadline")
    if code in SINGLE_AMOUNT_KINDS:
        amounts = [(SINGLE_AMOUNT_KINDS[code], flt(doc.get("amount_to_pay")))]
    elif code == PROPERTY_KIND:
        amounts = [
            (PROPERTY_ROWS[row.row_code], flt(row.value))
            for row in doc.get("rows") or []
            if row.get("row_code") in PROPERTY_ROWS
        ]
    else:
        amounts = []
    if code == EP_FOP_KIND:
        amounts += ep3_levy(doc)
    return [
        accrual(doc, charge, period, amount, deadline, number)
        for number, (charge, amount) in enumerate(amounts, start=1)
        if amount > 0
    ]


def ssc_rows(doc):
    """Receipt of the SSC Self Calculation: the header, the period is the first day of the quarter."""
    if flt(doc.get("total_amount")) <= 0:
        return []
    first_month = 3 * (int(doc.quarter) - 1) + 1
    period = getdate(f"{int(doc.year)}-{first_month:02d}-01")
    return [accrual(doc, "ssc_self", period, doc.total_amount, doc.get("payment_deadline"), 1)]
