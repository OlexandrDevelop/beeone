# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Receipt (ROZ-006): retail receipt, structure, numbering and rights.

Single source of truth: docs/роздріб/чек.md.
Totals (ROZ-070), checks, fiscalization and movements belong to later tasks.

The cashier works only with the receipts of the registers allowed to them by a User Permission on
POS Register. Frappe has no role inheritance, so the user is restricted only when the cashier role is
the only role that gives rights on the document.
"""

import uuid

import frappe
from frappe import _
from frappe.beeone.registers import posting
from frappe.utils import flt, get_datetime, getdate, nowdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.forms import recalculate_totals
from hivefirm.core.numbering import name_for
from hivefirm.retail import amounts, pricing_adapter, receipt_states, shift_service, stock_adapter

DEFAULT_PREFIX = "Ч"
CASHIER_ROLE = "Касир"
# the roles that see the receipts of every register
WIDE_ROLES = {"Адміністратор", "Бухгалтер-обліковець", "Керівник", "System Manager"}
MANAGER_ROLE = "Керівник"
CURRENCY = "UAH"
EDITABLE_STATUSES = ("draft", "awaiting_payment")
FISCAL_STATUSES = ("fiscalized", "offline_pending")

SHIFT_NOT_OPEN = "Чек можна провести лише у відкритій зміні"
REGISTER_SHIFT_CLOSED = "Зміну на касі „{0}“ закрито: відкрийте зміну"
NOT_A_CASHIER = "Користувач не є касиром каси „{0}“"
DATE_OUTSIDE_SHIFT = "Дата чека поза зміною"
DATE_MANAGER_ONLY = "Змінювати дату чека може лише керівник"
NOT_NATIONAL_CURRENCY = "Чек оформлюється в національній валюті"
NO_ROWS = "Додайте товари до чека"
QTY_NOT_POSITIVE = "У рядку {0} кількість має бути більшою за нуль"
QTY_NOT_WHOLE = "У рядку {0} кількість має бути цілою"
PRICE_NOT_POSITIVE = "У рядку {0} ціна має бути більшою за нуль"
DISCOUNT_OVER_AMOUNT = "Знижка в рядку {0} більша за суму"
AMOUNT_MISMATCH = "Сума в рядку {0} не відповідає кількості й ціні"
VAT_MISMATCH = "Сума ПДВ у рядку {0} не відповідає ставці"
NO_PRICE = "Для „{0}“ не задано ціну (вид цін „{1}“)"
DOCUMENT_NOT_POSITIVE = "Сума чека має бути більшою за нуль"
SERIAL_COUNT = "У рядку {0} вказано {1} серійних номерів із {2}"
SERIAL_SOLD = "Серійний номер „{0}“ уже продано"
FISCAL_CODE_REQUIRED = "Для фіскалізованого чека вкажіть фіскальний код"
FISCAL_CODE_USED = "Фіскальний код {0} уже використано на касі „{1}“"


def _own_registers_only(user) -> bool:
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return CASHIER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_registers(user) -> list[str]:
    return frappe.get_all(
        "User Permission",
        filters={"user": user, "allow": "POS Register"},
        pluck="for_value",
        ignore_permissions=True,
    )


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_registers_only(user):
        return True
    return bool(doc.get("pos_register")) and doc.get("pos_register") in _own_registers(user)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if not _own_registers_only(user):
        return ""
    registers = _own_registers(user)
    if not registers:
        return "1=0"
    return "`tabPOS Receipt`.`pos_register` in ({})".format(", ".join(frappe.db.escape(r) for r in registers))


class POSReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_validate(self):
        if not self.receipt_uid:
            self.receipt_uid = str(uuid.uuid4())
        if not self.receipt_status:
            self.receipt_status = "draft"
        if not self.fiscal_mode:
            self.fiscal_mode = "online"
        if self.amount_includes_vat is None:
            self.amount_includes_vat = 1

    def validate(self):
        receipt_states.check_manual_change(self)
        # ROZ-078: header and row checks run before the totals so a row filled through the API is not rewritten silently
        self.check_header()
        self.check_rows()
        self.check_fiscal_code()
        # ROZ-073: the totals are recomputed on the server at every save
        recalculate_totals(self)

    def before_submit(self):
        if self.is_new_receipt_state():
            self.check_shift()
        posting.check_period_lock(self)
        if not self.get("inventory"):
            frappe.throw(_(NO_ROWS))
        self.check_rows()
        if flt(self.document_amount) <= 0:
            frappe.throw(_(DOCUMENT_NOT_POSITIVE))
        self.check_serials()

    # ---------------------------------------------------------------- ROZ-078 checks

    def is_new_receipt_state(self) -> bool:
        return self.is_new() or (self.receipt_status or "draft") in (*EDITABLE_STATUSES, *FISCAL_STATUSES)

    def _register_title(self):
        return frappe.db.get_value("POS Register", self.pos_register, "title") or self.pos_register

    def check_header(self):
        if self.currency and self.currency != CURRENCY:
            frappe.throw(_(NOT_NATIONAL_CURRENCY))
        if not self.pos_register:
            return
        editable = self.is_new() or (self.receipt_status or "draft") in EDITABLE_STATUSES
        if editable:
            cashiers = frappe.get_all(
                "POS Register Cashier",
                filters={"parent": self.pos_register, "parenttype": "POS Register"},
                pluck="user",
                ignore_permissions=True,
            )
            if self.cashier and self.cashier not in cashiers:
                frappe.throw(_(NOT_A_CASHIER).format(self._register_title()))
            self.check_shift()
            self.check_date()
        if self.docstatus == 0:
            posting.check_period_lock(self)

    def check_shift(self):
        if not self.pos_register:
            return
        if not self.shift:
            if not frappe.db.exists("POS Shift", {"pos_register": self.pos_register, "shift_state": "open"}):
                frappe.throw(_(REGISTER_SHIFT_CLOSED).format(self._register_title()))
            return
        values = frappe.db.get_value("POS Shift", self.shift, ["pos_register", "shift_state"], as_dict=True)
        if not values or values.pos_register != self.pos_register or values.shift_state != "open":
            if not frappe.db.exists("POS Shift", {"pos_register": self.pos_register, "shift_state": "open"}):
                frappe.throw(_(REGISTER_SHIFT_CLOSED).format(self._register_title()))
            frappe.throw(_(SHIFT_NOT_OPEN))
        if self.is_new():
            shift_service.check_shift_age(self.shift)

    def check_date(self):
        if not self.shift or not self.posting_date:
            return
        opened = shift_service._opened_at(self.shift)
        if self.posting_time:
            moment = get_datetime(f"{getdate(self.posting_date)} {self.posting_time}")
        else:
            moment = get_datetime(getdate(self.posting_date))
            opened = get_datetime(opened.date())
        if moment < opened:
            frappe.throw(_(DATE_OUTSIDE_SHIFT))
        if self._date_edited() and frappe.session.user != "Administrator" and MANAGER_ROLE not in frappe.get_roles():
            frappe.throw(_(DATE_MANAGER_ONLY))

    def _date_edited(self) -> bool:
        before = self.get_doc_before_save()
        if before is None:
            return getdate(self.posting_date) != getdate(nowdate())
        return (
            getdate(before.posting_date) != getdate(self.posting_date)
            or str(before.posting_time or "") != str(self.posting_time or "")
        )

    def check_rows(self):
        is_manager = frappe.session.user == "Administrator" or MANAGER_ROLE in frappe.get_roles()
        for number, row in enumerate(self.get("inventory") or [], start=1):
            qty = flt(row.qty)
            if qty <= 0:
                frappe.throw(_(QTY_NOT_POSITIVE).format(number))
            if row.item and row.uom and frappe.db.get_value("UOM", row.uom, "is_integer") and qty != int(qty):
                frappe.throw(_(QTY_NOT_WHOLE).format(number))
            price = flt(row.price)
            if price < 0 or (price == 0 and not is_manager):
                self.throw_zero_price(row, number)
            gross = amounts.gross_of(qty, price)
            if amounts.dec(row.discount_amount) > gross:
                frappe.throw(_(DISCOUNT_OVER_AMOUNT).format(number))
            rate = (frappe.db.get_value("VAT Rate", row.vat_rate, "rate") if row.vat_rate else 0) or 0
            expected = amounts.row_amounts(qty, price, row.discount_amount, rate)
            if amounts.round2(row.amount) != expected["amount"]:
                frappe.throw(_(AMOUNT_MISMATCH).format(number))
            if amounts.round2(row.vat_amount) != expected["vat_amount"]:
                frappe.throw(_(VAT_MISMATCH).format(number))

    def throw_zero_price(self, row, number):
        """No price in the price type is reported as such; a price of zero is «ціна має бути більшою за нуль»."""
        found = pricing_adapter.get_price(
            self.price_type, row.item, row.item_variant, row.uom, self.posting_date or nowdate()
        )
        if found is None and row.item and self.price_type:
            title = frappe.db.get_value("Item", row.item, "item_name") or row.item
            price_type = frappe.db.get_value("Price Type", self.price_type, "title") or self.price_type
            frappe.throw(_(NO_PRICE).format(title, price_type))
        frappe.throw(_(PRICE_NOT_POSITIVE).format(number))

    def check_serials(self):
        by_row: dict = {}
        for serial in self.get("serial_numbers") or []:
            by_row.setdefault(str(serial.inventory_row), []).append(serial)
        for number, row in enumerate(self.get("inventory") or [], start=1):
            if not row.item or not frappe.db.get_value("Item", row.item, "use_serial_numbers"):
                continue
            serials = [s for s in by_row.get(str(row.idx or number), []) if s.serial_number]
            qty = flt(row.qty)
            if len(serials) != qty:
                frappe.throw(_(SERIAL_COUNT).format(number, len(serials), int(qty) if qty == int(qty) else qty))
            in_stock = set(stock_adapter.serials_in_stock(self.warehouse, row.item))
            for serial in serials:
                if serial.serial_number not in in_stock:
                    code = frappe.db.get_value("Serial Number", serial.serial_number, "code") or serial.serial_number
                    frappe.throw(_(SERIAL_SOLD).format(code))

    def check_fiscal_code(self):
        if self.receipt_status not in FISCAL_STATUSES:
            return
        if not self.fiscal_code:
            frappe.throw(_(FISCAL_CODE_REQUIRED))
        if frappe.db.exists(
            "POS Receipt",
            {"pos_register": self.pos_register, "fiscal_code": self.fiscal_code, "name": ["!=", self.name or ""]},
        ):
            frappe.throw(_(FISCAL_CODE_USED).format(self.fiscal_code, self._register_title()))

    def make_movements(self):
        return {}
