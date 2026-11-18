# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Manual Operation document, «Операція (ручна)» (FIN-009): structure, numbering, rights.

Field reactions, checks and posting are added by FIN-470…FIN-477.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ОП"
SIDES = ("debit", "credit")
MAX_SUBCONTO = 3


class ManualOperation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        # total_amount = Σ |amount| of the entries (docs/фінанси/операція.md, «Підсумки документа»)
        self.total_amount = flt(sum(abs(flt(row.amount)) for row in self.get("entries") or []), 2)
        self.check_entries()

    def check_entries(self):
        """Rules of `normalize_accounting_entry` for every row (FIN-474); the message starts with «Рядок {n}: »."""
        for index, row in enumerate(self.get("entries") or [], start=1):
            try:
                _check_entry(row)
            except frappe.ValidationError as error:
                frappe.throw(f"Рядок {index}: {_message(error)}")


def _message(error):
    return str(error.args[0]) if error.args else str(error)


def _account(name):
    if not name:
        return None
    return frappe.db.get_value(
        "Management Account",
        name,
        ["code", "is_group", "off_balance", "currency_accounting", "quantity_accounting"],
        as_dict=True,
    )


def _subconto(row, side):
    """[(kind, type, value)] of the three subconto slots of a side."""
    return [
        (
            number,
            row.get(f"subconto_{side}_type_{number}"),
            row.get(f"subconto_{side}_{number}"),
        )
        for number in range(1, MAX_SUBCONTO + 1)
    ]


def _check_entry(row):
    accounts = {side: _account(row.get(f"{side}_account")) for side in SIDES}
    present = [a for a in accounts.values() if a]
    if not present:
        frappe.throw("Не вказано жодного рахунку")
    for account in present:
        if account.is_group:
            frappe.throw("Груповий рахунок не проводиться")
    off_balance = {bool(cint(a.off_balance)) for a in present}
    if len(off_balance) > 1:
        frappe.throw("Балансовий і позабалансовий рахунки в одній проводці заборонені")
    if len(present) == 1 and not off_balance.pop():
        frappe.throw("Для балансового рахунку потрібні обидві сторони")

    if (
        len(present) == 2
        and row.debit_account == row.credit_account
        and _same_subconto(row)
    ):
        frappe.throw("Дебет і кредит збігаються")

    _check_subconto(row, accounts)
    _check_currency(row, present)

    quantity_account = any(cint(a.quantity_accounting) for a in present)
    quantity = flt(row.get("quantity")) if quantity_account else 0
    if not flt(row.get("amount")) and not quantity:
        frappe.throw("Сума і кількість не можуть бути нульовими одночасно")


def _same_subconto(row):
    return all(
        (d[1] or None) == (c[1] or None) and (d[2] or None) == (c[2] or None)
        for d, c in zip(_subconto(row, "debit"), _subconto(row, "credit"))
    )


def _check_subconto(row, accounts):
    for side in SIDES:
        account = accounts[side]
        if not account:
            continue
        kinds = frappe.get_all(
            "Management Account Subconto",
            filters={"parent": row.get(f"{side}_account"), "parenttype": "Management Account"},
            fields=["reference_doctype", "is_dynamic"],
            order_by="idx asc",
            limit=MAX_SUBCONTO,
            ignore_permissions=True,
        )
        for number, kind in enumerate(kinds, start=1):
            if not row.get(f"subconto_{side}_{number}"):
                dynamic = kind.is_dynamic or not kind.reference_doctype
                title = _("Документ розрахунків" if dynamic else kind.reference_doctype)
                frappe.throw(f"Не заповнено субконто „{title}“ рахунку {account.code}")


def _check_currency(row, present):
    currency = row.get("currency")
    for account in present:
        if cint(account.currency_accounting) and not currency:
            frappe.throw(f"Для валютного рахунку {account.code} вкажіть валюту")
    if (
        currency
        and any(cint(a.currency_accounting) for a in present)
        and not cint(frappe.db.get_value("Currency", currency, "enabled"))
    ):
        frappe.throw(f"Валюта „{currency}“ вимкнена")
