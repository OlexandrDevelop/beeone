# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Loan Interest Accrual document, «Нарахування відсотків за кредитами» (GRO-340): structure, numbering, rights.

Field reactions and the A1 calculation are in loan_interest_accrual_form.py (GRO-341); checks and posting are not implemented here.
Source: docs/гроші/нарахування-відсотків-за-кредитами.md (Нумерація і дата; Поля шапки; Табличні частини; Права).
"""

from hivefirm.money.doctype.loan_interest_accrual import loan_interest_accrual_form as form
from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "НВ"


class LoanInterestAccrual(HiveFirmDocument):
    def autoname(self):
        # default rule: НВ-2026-00001, the counter restarts every year per organization
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        # `amount` and `total_amount` are derived: never trust the values from the client
        for row in self.get("loans") or []:
            form.recalc_amount(self, row)
        form.calc_total(self)
