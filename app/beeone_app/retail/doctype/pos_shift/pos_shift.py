# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Shift (ROZ-004, ROZ-051): cash register shift; not posted, no movements.

Single source of truth: docs/роздріб/зміна.md.
Totals (ROZ-050); states (ROZ-052, beeone_app.retail.shift_states) and provider calls (ROZ-053…ROZ-059) belong to later tasks.
"""

from datetime import timedelta

import frappe
from frappe import _
from frappe.beeone.registers import posting
from frappe.utils import flt, get_datetime, getdate, now_datetime, today

from beeone_app.core.choice import choice
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.retail import shift_states

DEFAULT_PREFIX = "ЗМ"
DEFAULT_SHIFT_MAX_HOURS = 24
DOCTYPE = "POS Shift"
UNCLOSED_STATES = ["open", "closing", "close_error"]
EDITABLE_AFTER_CLOSE = ("comment", "counted_cash")
ADMIN_ROLE = "Адміністратор"

NOT_REGISTER_CASHIER = "Користувач не є касиром каси „{0}“"
ALREADY_OPEN = "На касі „{0}“ уже відкрито зміну {1}"
NO_FISCAL_DEVICE = "Касі „{0}“ не підключено фіскальний пристрій"
CLOSE_PREVIOUS = "Закрийте попередню зміну"
OPENED_BEFORE_PREVIOUS_CLOSE = "Дата відкриття раніше за закриття попередньої зміни"
NEGATIVE_OPENING_CASH = "Залишок готівки в касі від'ємний"
Z_REPORT_ONLY_WHEN_CLOSED = "Номер Z-звіту має бути лише в закритій зміні"
Z_REPORT_MISSING = "Для закритої зміни не вказано номер Z-звіту"
OFFLINE_NOT_ALLOWED = "Офлайн-режим для пристрою не дозволено"
REPORT_EXISTS = "Для зміни {0} звіт уже створено"
CLOSED_IMMUTABLE = "Закриту зміну змінювати не можна"
DELETE_FORBIDDEN = "Зміну з чеками або Z-звітом видалити не можна"
FIELD_MISMATCH = "{0} зміни не збігається з касою „{1}“"

# fields of the shift that are not "user data" when looking for changes of a closed shift
_SERVICE_FIELDS = {"modified", "modified_by", "creation", "owner", "idx", "docstatus"}


def _shift_max_hours(on_date=None):
    """The latest global Tax Parameter shift_max_hours valid up to the date, else 24."""
    rows = frappe.get_all(
        "Tax Parameter",
        filters={"parameter": "shift_max_hours", "valid_from": ["<=", on_date or today()]},
        or_filters=[["organization", "is", "not set"]],
        fields=["value", "organization"],
        order_by="valid_from desc, creation desc",
        limit=5,
    )
    for row in rows:
        if not row.organization and row.value:
            return flt(row.value)
    return DEFAULT_SHIFT_MAX_HOURS


def _register_cashiers(pos_register):
    if not pos_register:
        return []
    return frappe.get_all(
        "POS Register Cashier", filters={"parenttype": "POS Register", "parent": pos_register}, pluck="user"
    )


def _opened_at(doc):
    return get_datetime(f"{getdate(doc.posting_date)} {doc.posting_time or '00:00:00'}")


@choice(DOCTYPE, "pos_register")
def pos_register_choice(doc, row=None):
    user = frappe.session.user
    mine = frappe.get_all("POS Register Cashier", filters={"parenttype": "POS Register", "user": user}, pluck="parent")
    busy = frappe.get_all("POS Shift", filters={"shift_state": ["in", UNCLOSED_STATES]}, pluck="pos_register")
    own = doc.get("pos_register")
    allowed = [name for name in dict.fromkeys(mine) if name not in busy or name == own]
    return {"name": ["in", allowed or [""]], "deletion_mark": 0}


@choice(DOCTYPE, "cashier")
def cashier_choice(doc, row=None):
    return {"name": ["in", _register_cashiers(doc.get("pos_register")) or [""]]}


class POSShift(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        shift_states.check_manual_change(self)
        if not self.is_new():
            self.check_editable()
        self.check_cashier()
        self.check_header_matches_register()
        self.check_single_open_shift()
        self.check_fiscal_device()
        if self.is_new():
            self.check_previous_shift()
        self.check_opening_cash()
        self.check_z_report_no()
        self.check_fiscal_mode()
        self.check_single_report()

    def on_trash(self):
        if frappe.db.exists("POS Receipt", {"shift": self.name}) or frappe.db.exists("POS Return", {"shift": self.name}):
            frappe.throw(_(DELETE_FORBIDDEN))
        if self.z_report_no or self.retail_report:
            frappe.throw(_(DELETE_FORBIDDEN))

    def check_editable(self):
        """A closed shift is changed by the Administrator only; before the report only comment and counted_cash."""
        before = self.get_doc_before_save()
        if not before or before.shift_state != "closed" or ADMIN_ROLE in frappe.get_roles():
            return
        if before.retail_report:
            frappe.throw(_(CLOSED_IMMUTABLE))
        for df in self.meta.get("fields"):
            name = df.fieldname
            if name in EDITABLE_AFTER_CLOSE or name in _SERVICE_FIELDS or df.fieldtype in ("Table", "Section Break", "Column Break"):
                continue
            if self.has_value_changed(name):
                frappe.throw(_(CLOSED_IMMUTABLE))

    def check_cashier(self):
        if not self.pos_register or not self.cashier:
            return
        if self.cashier not in _register_cashiers(self.pos_register):
            frappe.throw(_(NOT_REGISTER_CASHIER).format(self.pos_register))

    def check_header_matches_register(self):
        if not self.pos_register:
            return
        values = frappe.db.get_value("POS Register", self.pos_register, ["organization", "store"], as_dict=True) or {}
        for field, label in (("organization", "Організація"), ("store", "Торгова точка")):
            if self.get(field) != values.get(field):
                frappe.throw(_(FIELD_MISMATCH).format(label, self.pos_register))

    def _other_unclosed(self):
        return frappe.get_all(
            "POS Shift",
            filters={
                "pos_register": self.pos_register,
                "shift_state": ["in", UNCLOSED_STATES],
                "name": ["!=", self.name or ""],
            },
            fields=["name", "posting_date", "posting_time"],
            order_by="posting_date, posting_time",
        )

    def check_single_open_shift(self):
        if not self.pos_register or self.shift_state not in UNCLOSED_STATES:
            return
        others = self._other_unclosed()
        if not others:
            return
        if self.is_new():
            limit = timedelta(hours=_shift_max_hours(self.posting_date))
            for other in others:
                started = get_datetime(f"{getdate(other.posting_date)} {other.posting_time or '00:00:00'}")
                if now_datetime() - started > limit:
                    frappe.throw(_(CLOSE_PREVIOUS))
        frappe.throw(_(ALREADY_OPEN).format(self.pos_register, others[0].name))

    def check_previous_shift(self):
        if not self.pos_register:
            return
        last_close = frappe.db.sql(
            "select max(closed_at) from `tabPOS Shift` where pos_register = %s and closed_at is not null and name != %s",
            (self.pos_register, self.name or ""),
        )[0][0]
        if last_close and self.posting_date and _opened_at(self) < get_datetime(last_close):
            frappe.throw(_(OPENED_BEFORE_PREVIOUS_CLOSE))
        posting.check_period_lock(self)

    def check_opening_cash(self):
        if flt(self.opening_cash) < 0:
            frappe.throw(_(NEGATIVE_OPENING_CASH))

    def check_z_report_no(self):
        closed = self.shift_state == "closed"
        if self.z_report_no and not closed:
            frappe.throw(_(Z_REPORT_ONLY_WHEN_CLOSED))
        if closed and not self.z_report_no:
            frappe.throw(_(Z_REPORT_MISSING))

    def check_fiscal_device(self):
        """A register gets its fiscal device from the cash program after the automatic setup (docs/роздріб/зміна.md)."""
        if not self.is_new() or not self.pos_register:
            return
        if not frappe.db.get_value("POS Register", self.pos_register, "fiscal_device"):
            title = frappe.db.get_value("POS Register", self.pos_register, "title") or self.pos_register
            frappe.throw(_(NO_FISCAL_DEVICE).format(title))

    def check_fiscal_mode(self):
        if self.fiscal_mode != "offline" or not self.pos_register:
            return
        device = frappe.db.get_value("POS Register", self.pos_register, "fiscal_device")
        if not device or not frappe.db.get_value("Fiscal Device Setting", device, "allow_offline"):
            frappe.throw(_(OFFLINE_NOT_ALLOWED))

    def check_single_report(self):
        if not self.retail_report or self.is_new():
            return
        before = self.get_doc_before_save()
        if before and before.retail_report and before.retail_report != self.retail_report:
            frappe.throw(_(REPORT_EXISTS).format(self.name))
