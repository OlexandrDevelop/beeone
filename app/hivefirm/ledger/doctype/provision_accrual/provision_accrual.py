# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Provision Accrual document, «Нарахування резервів» (BUH-218): structure, numbering, rights.

Totals (BUH-219): `required_amount` = Σ `amount`; for the doubtful debts `current_balance` is the credit balance of 38 on the
date without this document and `delta = required_amount − current_balance`.
Vacations (BUH-226): `delta = required_amount`, `current_balance` is the credit balance of 471. Warranty: `current_balance` is
the credit balance of 473 and `delta = required_amount − storno` (A3). Checks and posting are not implemented here.
Source: docs/бухоблік/нарахування-резервів.md (Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Права;
Підсумки документа).
"""

from decimal import Decimal

from frappe.utils import get_last_day, getdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for
from hivefirm.ledger import provisions

DEFAULT_PREFIX = "НР"
DOCTYPE = "Provision Accrual"
TABLE = "rows"
DOUBTFUL = "doubtful_debts"
VACATION = "vacation"
WARRANTY = "warranty"


def month_end(date):
    return getdate(get_last_day(getdate(date)))


def recalc_row(row):
    row.amount = provisions.calc_amount(row.get("base_amount"), row.get("percent"))


def recalc_totals(doc):
    rows = doc.get(TABLE) or []
    for row in rows:
        recalc_row(row)
    required = sum((provisions.money(row.get("amount")) for row in rows), Decimal(0))
    doc.required_amount = float(required)
    if doc.get("operation_kind") == DOUBTFUL and doc.get("organization") and doc.get("posting_date"):
        exclude = (DOCTYPE, doc.get("name")) if doc.get("name") else None
        doc.current_balance = provisions.current_balance(doc.organization, doc.posting_date, exclude)
        doc.delta = float(required - provisions.money(doc.current_balance))
    elif doc.get("operation_kind") == VACATION:
        doc.delta = float(required)
        doc.current_balance = _reserve_balance(doc, provisions.VACATION_RESERVE_ACCOUNT)
    elif doc.get("operation_kind") == WARRANTY:
        doc.current_balance = _reserve_balance(doc, provisions.WARRANTY_RESERVE_ACCOUNT)
        storno = sum(provisions.warranty_storno(doc.organization, doc.posting_date, _exclude(doc)).values(), 0) if (
            doc.get("organization") and doc.get("posting_date")
        ) else 0
        doc.delta = float(required - provisions.money(storno))


def _exclude(doc):
    return (DOCTYPE, doc.get("name")) if doc.get("name") else None


def _reserve_balance(doc, account):
    if not (doc.get("organization") and doc.get("posting_date")):
        return 0.0
    return provisions.reserve_credit_balance(doc.organization, account, doc.posting_date, _exclude(doc))


class ProvisionAccrual(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
