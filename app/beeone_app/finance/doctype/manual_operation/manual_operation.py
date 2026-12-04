# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Manual Operation document, «Операція (ручна)» (FIN-009): structure, numbering, rights.

Field reactions, checks and posting are added by FIN-470…FIN-477.
Source: docs/фінанси/операція.md (Рухи по регістрах › Управлінський, Скасування проведення).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ОП"
SIDES = ("debit", "credit")
MAX_SUBCONTO = 3
MANAGEMENT_ENTRY = "Management Entry"
MOVEMENT_REGISTERS = [MANAGEMENT_ENTRY]


def ensure_movement_registers():
    """FIN-476: declare the registers the document writes (idempotent; the registers must exist)."""
    if not getattr(frappe, "db", None) or not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Manual Operation")
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Manual Operation", wanted)


def on_doctype_update():
    ensure_movement_registers()


class ManualOperation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    @property
    def document_state(self) -> str:
        """FIN-478: «Позначений на видалення» / «Проведений» / «Не проведений» (docs: Статуси)."""
        if cint(self.get("deletion_mark")):
            return _("Позначений на видалення")
        return _("Проведений") if cint(self.get("docstatus")) == 1 else _("Не проведений")

    def check_deletion_mark(self):
        """Marking for deletion is a transition of an unposted document only (and back)."""
        if cint(self.get("deletion_mark")) and cint(self.get("docstatus")) == 1:
            frappe.throw(_("Проведений документ не можна позначити на видалення"))

    def validate(self):
        self.check_deletion_mark()
        self.check_header()
        self.check_number()
        self.check_period()
        # total_amount = Σ |amount| of the entries (docs/фінанси/операція.md, «Підсумки документа»)
        self.total_amount = flt(sum(abs(flt(row.amount)) for row in self.get("entries") or []), 2)
        self.check_entries()

    def before_submit(self):
        ensure_movement_registers()
        self.check_post()

    def before_cancel(self):
        ensure_movement_registers()
        self.check_period()

    def before_repost(self):
        ensure_movement_registers()
        self.check_post()

    def before_update_after_submit(self):
        self.check_deletion_mark()
        ensure_movement_registers()
        self.check_period()

    def _check_before_post(self):
        if self.get("deletion_mark"):
            frappe.throw(_("Документ позначено на видалення"))
        self.check_period()

    def _check_before_unpost(self):
        self.check_period()

    def _post_movements(self):
        ensure_movement_registers()
        super()._post_movements()

    def _unpost_movements(self):
        ensure_movement_registers()
        super()._unpost_movements()

    def make_movements(self, movements=None) -> dict[str, list[dict]]:
        """FIN-476: returns only key 'Management Entry', one entry per row of entries (УП-ОП-1)."""
        entries = []
        date_value = self.get("posting_date") or frappe.utils.today()
        time_value = self.get("posting_time")
        posting_datetime = f"{date_value} {time_value}" if date_value and time_value else date_value

        for row in self.get("entries") or []:
            amount = flt(row.get("amount"))
            quantity = flt(row.get("quantity"))
            # 5. Рядки з обома нульовими (сума, кількість) на запис не потрапляють (за FIN-474 їх немає).
            if not amount and not quantity:
                continue

            dr_acc = _account(row.get("debit_account"))
            cr_acc = _account(row.get("credit_account"))

            dr_qty = bool(dr_acc and cint(dr_acc.quantity_accounting))
            cr_qty = bool(cr_acc and cint(cr_acc.quantity_accounting))
            quantity_debit = quantity if dr_qty else 0.0
            quantity_credit = quantity if cr_qty else 0.0

            dr_cur = bool(dr_acc and cint(dr_acc.currency_accounting))
            cr_cur = bool(cr_acc and cint(cr_acc.currency_accounting))
            currency_amount = flt(row.get("currency_amount"))
            currency_amount_debit = currency_amount if dr_cur else 0.0
            currency_amount_credit = currency_amount if cr_cur else 0.0
            currency = row.get("currency") if (dr_cur or cr_cur) else None

            content = (row.get("entry_content") or "").strip() or (self.get("content") or "").strip() or None

            entry = {
                "organization": self.organization,
                "posting_date": posting_datetime,
                "debit_account": row.get("debit_account"),
                "credit_account": row.get("credit_account"),
                "amount": amount,
                "quantity_debit": quantity_debit,
                "quantity_credit": quantity_credit,
                "currency": currency,
                "currency_amount_debit": currency_amount_debit,
                "currency_amount_credit": currency_amount_credit,
                "content": content,
            }

            for side in SIDES:
                acc_name = row.get(f"{side}_account")
                kinds = _account_subconto_kinds(acc_name) if acc_name else []
                for number in range(1, MAX_SUBCONTO + 1):
                    val_field = f"subconto_{side}_{number}"
                    type_field = f"subconto_{side}_type_{number}"
                    val = row.get(val_field)
                    if not val or number > len(kinds):
                        entry[val_field] = None
                        entry[type_field] = None
                        continue
                    typ = row.get(type_field)
                    if not typ and kinds and not kinds[number - 1].get("is_dynamic"):
                        typ = kinds[number - 1].get("reference_doctype")
                    entry[val_field] = val
                    entry[type_field] = typ

            entries.append(entry)

        result = {MANAGEMENT_ENTRY: entries}
        if movements is not None and hasattr(movements, "set"):
            movements.set(MANAGEMENT_ENTRY, entries)
        return result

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
        posting = getattr(self, "_action", None) in ("submit", "repost")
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
    if not name or not getattr(frappe, "db", None):
        return None
    return frappe.db.get_value(
        "Management Account",
        name,
        ["code", "is_group", "off_balance", "currency_accounting", "quantity_accounting"],
        as_dict=True,
    )


def _account_subconto_kinds(account_name):
    if not account_name or not getattr(frappe, "db", None):
        return []
    return frappe.get_all(
        "Management Account Subconto",
        filters={"parent": account_name, "parenttype": "Management Account"},
        fields=["reference_doctype", "is_dynamic"],
        order_by="idx asc",
        limit=MAX_SUBCONTO,
        ignore_permissions=True,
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
        kinds = _account_subconto_kinds(row.get(f"{side}_account"))
        for number, kind in enumerate(kinds, start=1):
            if not row.get(f"subconto_{side}_{number}"):
                dynamic = kind.get("is_dynamic") or not kind.get("reference_doctype")
                title = _("Документ розрахунків" if dynamic else kind.get("reference_doctype"))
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
