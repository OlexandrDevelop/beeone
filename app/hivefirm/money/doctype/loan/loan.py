# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Loan catalog (docs/гроші/кредити-і-позики.md, GRO-330)."""

import frappe

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.money.enums import LOAN_KIND

HRYVNIA = "UAH"

# A1 (docs/гроші/кредити-і-позики.md): (loan_kind, term_kind) -> (hryvnia account, foreign currency account)
LEDGER_ACCOUNTS = {
    ("bank_credit", "short_term"): ("601", "602"),
    ("bank_credit", "long_term"): ("501", "502"),
    ("loan", "short_term"): ("685", "685"),
    ("loan", "long_term"): ("505", "506"),
    ("repayable_aid", "short_term"): ("685", "685"),
    ("repayable_aid", "long_term"): ("55", "55"),
}


def ledger_account_for(loan_kind, term_kind, currency):
    """A1: the ledger account code of the loan; None when the kind or the term is not set. Account 605 is not used."""
    accounts = LEDGER_ACCOUNTS.get((loan_kind, term_kind))
    if not accounts:
        return None
    return accounts[0] if currency in (None, "", HRYVNIA) else accounts[1]


class Loan(HiveFirmCatalog):
    """Received bank credits, loans and repayable financial aid: the terms of one loan contract."""

    def autoname(self):
        # Nine-digit codes sort lexically like numbers.
        existing = frappe.get_all(
            "Loan",
            filters={"code": ["is", "set"]},
            fields=["code"],
            order_by="code desc",
            limit_page_length=1,
        )
        last_code = existing[0].get("code") if existing else None
        self.code = f"{int(last_code or 0) + 1:09d}"
        self.name = self.code

    def validate(self):
        super().validate()
        # The organization and the currency are not chosen by hand: they are those of the contract.
        if self.contract:
            organization, currency = frappe.db.get_value(
                "Counterparty Contract", self.contract, ["organization", "settlement_currency"]
            ) or (None, None)
            self.organization = organization
            self.currency = currency

        self.ledger_account = ledger_account_for(self.loan_kind, self.term_kind, self.currency)
        if self.ledger_account and not frappe.db.exists("Ledger Account", self.ledger_account):
            self.ledger_account = None
        if not (self.loan_title or "").strip():
            self.loan_title = self.default_title()

    def default_title(self):
        """«{вид} {кредитор} {номер договору}»."""
        kind = dict(LOAN_KIND).get(self.loan_kind, "")
        lender = frappe.db.get_value("Counterparty", self.lender, "counterparty_name") if self.lender else ""
        number = frappe.db.get_value("Counterparty Contract", self.contract, "contract_number") if self.contract else ""
        return " ".join(part for part in (kind, lender, number) if part)[:150]
