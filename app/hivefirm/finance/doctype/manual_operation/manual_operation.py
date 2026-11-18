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
        self.check_header()
        self.check_number()
        self.check_period()
        # total_amount = Σ |amount| of the entries (docs/фінанси/операція.md, «Підсумки документа»)
        self.total_amount = flt(sum(abs(flt(row.amount)) for row in self.get("entries") or []), 2)
        self.check_entries()

    def before_submit(self):
        self.check_post()

    def before_cancel(self):
        self.check_period()

    def before_update_after_submit(self):
        self.check_period()

    def check_header(self):
        """Required header fields, at saving (docs: «Перевірки при записі і проведенні»)."""
        if not self.get("organization"):
            frappe.throw("Не заповнено поле „Організація“")
        if not (self.get("content") or "").strip():
            frappe.throw("Вкажіть зміст операції")

    def check_number(self):
        """The number is unique within the organization and the year."""
        if not (self.get("name") and self.is_new()):
            return
        year = str(self.get("posting_date") or frappe.utils.today())[:4]
        for other in frappe.get_all(
            self.doctype, filters={"name": self.name}, fields=["organization", "posting_date"]
        ):
            if other.organization == self.organization and str(other.posting_date)[:4] == year:
                frappe.throw(f"Документ з номером {self.name} вже існує")

    def check_period(self):
        """The date is not in a closed period: saving, posting, cancelling."""
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw("Дата документа в закритому періоді")

    def check_post(self):
        """Checks at posting: entries exist, result account 80 only with the right (docs table)."""
        rows = self.get("entries") or []
        if not rows:
            frappe.throw("Не заповнено проводки")
        self.check_period()
        if not self.service_allowed() and not _may_change_result_accounts():
            for row in rows:
                for side in SIDES:
                    account = _account(row.get(f"{side}_account"))
                    if account and _is_result_account(account.code):
                        frappe.throw("Рахунок 80 змінює лише закриття місяця")

    def service_allowed(self):
        """The month closing passes `allow_service = True`."""
        return bool(self.flags.get("allow_service") or self.get("allow_service"))

    def check_entries(self):
        """Rules of `normalize_accounting_entry` for every row (FIN-474).

        At saving the message starts with «Рядок {n}: »; at posting it is «Не вдалося сформувати проводку {Дт} — {Кт}: {причина}».
        """
        posting = getattr(self, "_action", None) == "submit"
        for index, row in enumerate(self.get("entries") or [], start=1):
            try:
                _check_entry(row)
            except frappe.ValidationError as error:
                if posting:
                    frappe.clear_messages()
                    codes = [(_account(row.get(f"{side}_account")) or {}).get("code") or "" for side in SIDES]
                    frappe.throw(f"Не вдалося сформувати проводку {codes[0]} — {codes[1]}: {_message(error)}")
                frappe.throw(f"Рядок {index}: {_message(error)}")


def _is_result_account(code):
    code = str(code or "")
    return code == "80" or code.startswith("80.")


def _may_change_result_accounts():
    user = frappe.session.user
    return user == "Administrator" or "Адміністратор" in frappe.get_roles(user)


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
