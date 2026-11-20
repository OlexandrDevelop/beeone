# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Dividend Accrual document, «Нарахування дивідендів» (BUH-231, BUH-232): structure, numbering, rights, rates and sums.

Checks and posting are not implemented here.
Source: docs/бухоблік/нарахування-дивідендів.md (Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа; Алгоритми › А1; Права).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ДВ"
TABLE = "founders"
LEGAL_ENTITY = "legal_entity"
PROFIT_TAX_SYSTEM = "general"


def money(value):
    """Decimal rounded to kopecks, half up."""
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _get(row, field, default=None):
    value = row.get(field) if hasattr(row, "get") else getattr(row, field, default)
    return default if value is None else value


def _set(row, field, value):
    if hasattr(row, "set"):
        row.set(field, value)
    else:
        row[field] = value


def is_profit_tax_payer(organization, day):
    """The organization's policy on the date puts it on the general system (a profit tax payer)."""
    from hivefirm.company.policy import policy_or_default

    found = policy_or_default(organization, day)
    return bool(found) and found.get("tax_system") == PROFIT_TAX_SYSTEM


def founder_kind(founder):
    return frappe.db.get_value("Counterparty", founder, "counterparty_kind") if founder else None


def rates_for(organization, day, founder):
    """A1: (pit_rate, military_levy_rate) of a founder on the date; a legal entity gets 0 and 0.

    Non-residents are not told apart in the data: their rate is entered by the accountant by hand
    (PKU art. 141.4.2), the rates of a resident individual are only the default.
    """
    from hivefirm.company.tax_parameters import tax_parameter

    if not founder or founder_kind(founder) == LEGAL_ENTITY:
        return 0.0, 0.0
    parameter = "pit_dividend_rate" if is_profit_tax_payer(organization, day) else "pit_dividend_rate_other"
    pit = tax_parameter(parameter, organization, day)
    levy = tax_parameter("military_levy_rate", organization, day)
    return float(pit or 0), float(levy or 0)


def candidate_rates(organization, day, founder):
    """Every pair A1 can give the founder on the date: with either dividend PIT rate."""
    from hivefirm.company.tax_parameters import tax_parameter

    if not founder or founder_kind(founder) == LEGAL_ENTITY:
        return {(0.0, 0.0)}
    levy = float(tax_parameter("military_levy_rate", organization, day) or 0)
    return {
        (float(tax_parameter(parameter, organization, day) or 0), levy)
        for parameter in ("pit_dividend_rate", "pit_dividend_rate_other")
    }


def recalc_row(row):
    amount = money(_get(row, "amount"))
    pit = money(amount * Decimal(str(_get(row, "pit_rate", 0))) / 100)
    levy = money(amount * Decimal(str(_get(row, "military_levy_rate", 0))) / 100)
    _set(row, "pit", float(pit))
    _set(row, "military_levy", float(levy))
    _set(row, "net", float(amount - pit - levy))


def recalc_totals(doc):
    rows = doc.get(TABLE) or []
    for row in rows:
        recalc_row(row)
    doc.total_amount = float(sum((money(_get(row, "amount")) for row in rows), Decimal(0)))


def totals_of(doc):
    """Σ pit, Σ military_levy, Σ net shown by the form."""
    rows = doc.get(TABLE) or []
    return {
        field: float(sum((money(_get(row, field)) for row in rows), Decimal(0)))
        for field in ("pit", "military_levy", "net")
    }


class DividendAccrual(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        for row in self.get(TABLE) or []:
            if founder_kind(row.founder) == LEGAL_ENTITY:
                row.pit_rate = 0
                row.military_levy_rate = 0
        recalc_totals(self)
