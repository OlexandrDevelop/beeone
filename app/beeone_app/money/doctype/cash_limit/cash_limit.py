# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe.model.document import Document
from frappe.utils import flt, getdate


class CashLimit(Document):
    """Periodic information register «Ліміти готівкових розрахунків» (GRO-010): structure only.

    The key is the pair (period_start, counterparty_type): it is the name. The duplicate is rejected before the
    INSERT, so the PostgreSQL transaction is not aborted.
    """

    def autoname(self):
        # the name is built from the key, so the mandatory key fields are checked before it
        self._validate_mandatory()
        self.name = f"{self.counterparty_type}-{self.period_start}"
        if frappe.db.exists("Cash Limit", self.name):
            raise frappe.DuplicateEntryError("Cash Limit", self.name, None)

    def validate(self):
        # a limit changes only by a new record with a new date; old records are edited by the Administrator only
        if not self.is_new() and frappe.session.user != "Administrator":
            frappe.throw(
                "Ліміт змінюється новим записом із новою датою; редагувати наявні записи може лише Адміністратор",
                frappe.PermissionError,
            )


COUNTERPARTY_TYPES = ("business", "individual")


def get_cash_limit(counterparty_type, on_date) -> float:
    """The daily cash settlement limit with a counterparty of the type on the date.

    The latest record with period_start <= on_date; without one — the constant cash_settlement_limit.
    """
    if counterparty_type not in COUNTERPARTY_TYPES:
        raise ValueError(f"Невідомий тип контрагента: {counterparty_type!r}")
    rows = frappe.get_all(
        "Cash Limit",
        filters={"counterparty_type": counterparty_type, "period_start": ("<=", getdate(on_date))},
        fields=["limit_amount"],
        order_by="period_start desc",
        limit=1,
    )
    if rows:
        return flt(rows[0].limit_amount, 2)

    from beeone_app.company.settings import get_setting

    return flt(get_setting("cash_settlement_limit"), 2)
