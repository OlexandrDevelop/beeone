# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Ledger Operation document, «Операція (бухгалтерська)» (BUH-008): structure, numbering, rights.

Field reactions are in ledger_operation_form.py; the checks at posting are BUH-104; the entries are written by BUH-105.
Source: docs/бухоблік/операція-бухгалтерська.md (Перевірки при записі і проведенні; Поведінка полів › Перевірки колонок).
"""

import frappe
from frappe.beeone.registers import posting
from frappe.beeone.registers.record_set import RecordSet, register_write
from frappe.utils import flt, formatdate, getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.entry_writer import write_entries

DEFAULT_PREFIX = "БО"
RULE_CODE = "ОБ"
SIDES = (("dr", "Дт"), ("cr", "Кт"))


def ensure_movement_registers():
    """Declare the register the document writes («Рухи» › Бухгалтерський), on migrate (idempotent)."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", LEDGER_ENTRY):
        return
    from beeone_app.ledger.postings.engine import _ensure_movements

    _ensure_movements("Ledger Operation")


class LedgerOperation(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        # at saving, before the framework mandatory check, so that the text of the docs is shown
        if not (self.operation_content or "").strip():
            frappe.throw("Не заповнено зміст операції")
        self.document_amount = flt(sum(flt(row.amount) for row in self.get("entries") or []), 2)

    def before_submit(self):
        self.check_post()

    def before_update_after_submit(self):
        # writing a posted document in place: the date must still be in an open period
        self.check_period()

    def check_post(self):
        """Checks at posting, in the order of the docs table; the first failed one is thrown."""
        rows = list(self.get("entries") or [])
        if not rows:
            frappe.throw("Не заповнено жодної проводки")
        if self.get("equity_change_kind") and not any(
            (row.get(f"account_{side}") or "").startswith("44") for row in rows for side, _title in SIDES
        ):
            frappe.throw(
                "Ознаку «Зміна облікової політики / Виправлення помилки» можна ставити лише на операцію "
                "з рахунком 44 «Нерозподілений прибуток»"
            )
        date = getdate(self.posting_date or frappe.utils.today())
        from beeone_app.ledger.policy import ledger_enabled_on

        if not ledger_enabled_on(self.organization, date):
            frappe.throw(
                f"Організація «{self.organization}» не веде бухоблік на {formatdate(date, 'dd.MM.yyyy')}; "
                "документ не може бути проведений"
            )
        self.check_period()
        chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Ledger Account"})
        for row in rows:
            _check_row(chart, row)
        from beeone_app.ledger.postings.deferred_expense import check_operation

        check_operation(self)

    def make_movements(self):
        """BUH-105: every row of «Проводки» is one entry of the ledger, no collapsing, no balance control."""
        entries = []
        for row in self.get("entries") or []:
            entry = {
                # a distinct key keeps equal rows apart: write_entries collapses entries equal in all fields but the sums
                "line_no": row.idx,
                "content": row.get("content") or self.operation_content,
                "rule_code": RULE_CODE,
                "is_manual": 1,
                "equity_change_kind": self.get("equity_change_kind") or None,
                "amount": flt(row.amount),
                "subconto_dr": _subconto(row, "dr"),
                "subconto_cr": _subconto(row, "cr"),
            }
            for side, _title in SIDES:
                entry[f"account_{side}"] = row.get(f"account_{side}")
                entry[f"currency_{side}"] = row.get(f"currency_{side}")
                entry[f"qty_{side}"] = flt(row.get(f"qty_{side}"))
                entry[f"currency_amount_{side}"] = flt(row.get(f"currency_amount_{side}"))
            entries.append(entry)
        return {LEDGER_ENTRY: entries}

    def _post_movements(self):
        # posting and writing a posted document in place replace the whole set; the closed period is refused by write_entries
        from beeone_app.ledger.postings.engine import _ensure_movements

        _ensure_movements(self.doctype)
        write_entries(self, self.make_movements()[LEDGER_ENTRY])

    def _unpost_movements(self):
        with register_write():
            RecordSet(LEDGER_ENTRY, self.doctype, self.name).delete()
        super()._unpost_movements()

    def check_period(self):
        if posting.period_locked(self):
            until = _lock_date(self)
            frappe.throw(
                f"Дата документа в закритому періоді (до {formatdate(until, 'dd.MM.yyyy')})"
                if until
                else "Дата документа в закритому періоді"
            )


def _lock_date(doc):
    """The latest lock date of the Period Lock records that close the day of the document."""
    records = []
    if doc.get("organization"):
        records = frappe.get_all("Period Lock", filters={"organization": doc.organization}, pluck="lock_date")
    if not records:
        records = frappe.get_all("Period Lock", filters=[["organization", "is", "not set"]], pluck="lock_date")
    day = getdate(doc.get("posting_date") or frappe.utils.today())
    dates = [getdate(value) for value in records if getdate(value) >= day]
    return max(dates) if dates else None


def _check_row(chart, row):
    """Rules of the entry row: texts of the columns «Рахунок Дт/Кт», «Валюта», «Сума»; other platform reasons as is."""
    number = row.idx
    accounts = {}
    for side, title in SIDES:
        name = row.get(f"account_{side}")
        if name:
            accounts[side] = frappe.db.get_value(
                "Ledger Account",
                name,
                ["name", "is_group", "off_balance", "quantity_accounting", "currency_accounting"],
                as_dict=True,
            )
    if not accounts:
        frappe.throw(f"Рядок {number}: не вказано жодного рахунку")
    if len(accounts) == 1:
        (present,) = accounts
        missing = "Кт" if present == "dr" else "Дт"
        if not accounts[present].off_balance:
            frappe.throw(f"Рядок {number}: без рахунку {missing} можна провести лише забалансовий рахунок")
    elif bool(accounts["dr"].off_balance) != bool(accounts["cr"].off_balance):
        frappe.throw(f"Рядок {number}: Балансовий і забалансовий рахунки не можна поєднувати в одній проводці")
    for account in accounts.values():
        if account.is_group:
            frappe.throw(f"Рядок {number}: рахунок {account.name} груповий, виберіть субрахунок")
    quantity = any(account.quantity_accounting and flt(row.get(f"qty_{side}")) for side, account in accounts.items())
    if not flt(row.amount) and not quantity:
        frappe.throw(f"Рядок {number}: не заповнено ні суму, ні кількість")
    for side, account in accounts.items():
        if account.currency_accounting and not row.get(f"currency_{side}"):
            frappe.throw(f"Рядок {number}: не вказано валюту рахунку {account.name}")
    try:
        _normalize(chart, row)
    except frappe.ValidationError as error:
        frappe.clear_messages()
        reason = str(error.args[0]) if error.args else str(error)
        frappe.throw(f"Рядок {number}: {reason}")


def _subconto(row, side):
    """{kind: value or (doctype, value)} of the filled subconto cells of a side, for `normalize_accounting_entry`."""
    values = {}
    for index in range(1, 4):
        kind, value = row.get(f"subconto_{side}_kind_{index}"), row.get(f"subconto_{side}_{index}")
        if kind and value:
            doctype = row.get(f"subconto_{side}_doctype_{index}")
            dynamic = frappe.db.get_value("Subconto Kind", kind, "is_dynamic")
            values[kind] = (doctype, value) if dynamic else value
    return values


def _normalize(chart, row):
    from frappe.beeone.accounting_meta import normalize_accounting_entry

    normalize_accounting_entry(
        chart,
        row.get("account_dr"),
        row.get("account_cr"),
        flt(row.amount),
        flt(row.get("qty_dr")),
        flt(row.get("qty_cr")),
        row.get("currency_dr"),
        row.get("currency_cr"),
        flt(row.get("currency_amount_dr")),
        flt(row.get("currency_amount_cr")),
        _subconto(row, "dr"),
        _subconto(row, "cr"),
    )
