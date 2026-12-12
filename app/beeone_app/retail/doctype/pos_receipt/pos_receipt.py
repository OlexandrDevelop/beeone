# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""POS Receipt (ROZ-006): retail receipt, structure, numbering and rights.

Single source of truth: docs/роздріб/чек.md.
Totals (ROZ-070) and checks are here; fiscalization is ROZ-080 (beeone_app.retail.fiscalization), movements are ROZ-083/084 (posting_stock, posting_sales) and later tasks.

The cashier works only with the receipts of the registers allowed to them by a User Permission on
POS Register. Frappe has no role inheritance, so the user is restricted only when the cashier role is
the only role that gives rights on the document.
"""

import re
import uuid

import frappe
from frappe import _
from frappe.beeone.registers import posting
from frappe.utils import add_to_date, flt, get_datetime, getdate, now_datetime, nowdate, validate_email_address

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.forms import recalculate_totals
from beeone_app.core.numbering import name_for
from beeone_app.retail import amounts, posting_book, posting_cash, posting_sales, posting_stock, pricing_adapter, receipt_states, shift_service, stock_adapter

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
PAYMENT_SUM = "Сума оплат {0} не дорівнює сумі чека {1}"
PAYMENT_NOT_POSITIVE = "У рядку оплати {0} сума має бути більшою за нуль"
PAYMENT_KIND_TWICE = "Вид оплати „{0}“ вказано двічі"
NO_ACQUIRING = "Для оплати карткою не задано еквайрингову угоду"
NO_AUTH_OR_RRN = "Вкажіть код авторизації та RRN"
CARD_OVER_TOTAL = "Оплата карткою перевищує суму чека"
CARD_NOT_MASKED = "Номер картки має бути замаскований"
CASH_RECEIVED_LOW = "Отримана сума менша за суму до оплати готівкою"
BAD_EMAIL = "Неправильна адреса електронної пошти"
OFFLINE_NOT_ALLOWED = "Офлайн-режим для каси не дозволено"
OFFLINE_TOO_LONG = "Офлайн-режим триває понад {0} год: з'єднайтеся з провайдером"
FISCALIZED_IMMUTABLE = "Чек фіскалізовано: зміни заборонені; оформіть повернення"
NOT_RETAIL_CUSTOMER = "Для чека без картки покупець має бути „Роздрібний покупець“"

MASK_MAX_LENGTH = 19
MASK_PATTERN = re.compile(r"^[0-9*Xx]+$")
# fields that stay writable after fiscalization: the comment, the report link, status and fiscal answers
FISCAL_WRITABLE = {
    "comment", "retail_report", "receipt_status", "fiscal_code", "fiscal_datetime", "fiscal_qr",
    "provider_message", "fiscal_mode", "docstatus", "deletion_mark",
}
SYSTEM_FIELDS = {"modified", "modified_by", "creation", "owner", "idx", "name", "parent", "parentfield", "parenttype", "doctype"}


def _own_registers_only(user) -> bool:
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return CASHIER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_registers(user) -> list[str]:
    """The registers of the cashier: those whose table «Касири» has the user, and those given by a User Permission."""
    cashier_of = frappe.get_all(
        "POS Register Cashier", filters={"user": user, "parenttype": "POS Register"}, pluck="parent", ignore_permissions=True
    )
    permitted = frappe.get_all(
        "User Permission",
        filters={"user": user, "allow": "POS Register"},
        pluck="for_value",
        ignore_permissions=True,
    )
    return sorted(set(cashier_of) | set(permitted))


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


class POSReceipt(BeeOneDocument):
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
        self.check_fiscalized_unchanged()
        # ROZ-078: header and row checks run before the totals so a row filled through the API is not rewritten silently
        self.check_header()
        self.check_rows()
        self.check_fiscal_code()
        # ROZ-073: the totals are recomputed on the server at every save
        recalculate_totals(self)
        # ROZ-079: payment, acquiring, offline and e-mail checks use the recomputed totals
        self.check_payments()
        self.check_cash_received()
        self.check_email()
        self.check_counterparty()
        self.check_offline()
        if self.receipt_status in FISCAL_STATUSES:
            self.check_payment_sum()

    def before_submit(self):
        posting_stock.ensure_movement_registers()
        posting_sales.ensure_movement_registers()
        posting_cash.ensure_movement_registers()
        posting_book.ensure_movement_registers()
        if self.is_new_receipt_state():
            self.check_shift()
        posting.check_period_lock(self)
        if not self.get("inventory"):
            frappe.throw(_(NO_ROWS))
        self.check_rows()
        if flt(self.document_amount) <= 0:
            frappe.throw(_(DOCUMENT_NOT_POSITIVE))
        self.check_serials()
        self.check_payments()
        self.check_payment_sum()

    def before_cancel(self):
        """ROZ-087: a fiscalized receipt and one waiting for sending are already in the tax service: no cancelling."""
        if (self.receipt_status or "draft") in FISCAL_STATUSES:
            frappe.throw(_(FISCALIZED_IMMUTABLE))
        posting.check_period_lock(self)

    def before_update_after_submit(self):
        """ROZ-087, editing in place (П17): only `comment` of a fiscalized receipt changes (the other fields are
        rejected by `check_fiscalized_unchanged` in validate); a closed period forbids even that."""
        before = self.get_doc_before_save()
        if before is not None and self._differs(before.get("comment"), self.get("comment")):
            posting.check_period_lock(self)

    def on_trash(self):
        """ROZ-087: only a draft is deleted; a fiscalized receipt is never removed."""
        if (self.receipt_status or "draft") in FISCAL_STATUSES:
            frappe.throw(_(FISCALIZED_IMMUTABLE))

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

    # ---------------------------------------------------------------- ROZ-079 checks

    def _payment_rows(self) -> list:
        return list(self.get("payments") or [])

    def _paid_by(self, kind) -> float:
        return sum(flt(r.amount) for r in self._payment_rows() if r.payment_kind == kind)

    def check_payments(self):
        rows = self._payment_rows()
        seen = set()
        for number, row in enumerate(rows, start=1):
            if flt(row.amount) <= 0:
                frappe.throw(_(PAYMENT_NOT_POSITIVE).format(number))
            if row.payment_kind in seen:
                frappe.throw(_(PAYMENT_KIND_TWICE).format(row.payment_kind))
            seen.add(row.payment_kind)
        cards = [r for r in rows if r.payment_kind == "card"]
        if not cards:
            return
        if not self.acquiring_contract:
            frappe.throw(_(NO_ACQUIRING))
        for row in cards:
            if not (row.auth_code or "").strip() or not (row.rrn or "").strip():
                frappe.throw(_(NO_AUTH_OR_RRN))
            if flt(row.amount) > flt(self.document_amount):
                frappe.throw(_(CARD_OVER_TOTAL))
            self.check_card_mask(row.card_mask)

    @staticmethod
    def check_card_mask(mask):
        mask = (mask or "").strip()
        if not mask:
            return
        # a full card number has no masking symbol
        if len(mask) > MASK_MAX_LENGTH or not MASK_PATTERN.match(mask) or mask.isdigit():
            frappe.throw(_(CARD_NOT_MASKED))

    def check_payment_sum(self):
        total = flt(self.document_amount, 2)
        paid = flt(sum(flt(r.amount) for r in self._payment_rows()), 2)
        if paid != total:
            frappe.throw(_(PAYMENT_SUM).format(f"{paid:.2f}", f"{total:.2f}"))

    def check_cash_received(self):
        cash = self._paid_by("cash")
        if cash and flt(self.cash_received) and flt(self.cash_received, 2) < flt(cash, 2):
            frappe.throw(_(CASH_RECEIVED_LOW))

    def check_email(self):
        if self.receipt_email and not validate_email_address(self.receipt_email, throw=False):
            frappe.throw(_(BAD_EMAIL))

    def check_counterparty(self):
        if self.discount_card or not self.pos_register or not self.counterparty:
            return
        customer = frappe.db.get_value("POS Register", self.pos_register, "retail_customer")
        if customer and self.counterparty != customer:
            frappe.throw(_(NOT_RETAIL_CUSTOMER))

    def _offline_started_at(self):
        """The moment of the oldest receipt of the register waiting for sending (own saved state included)."""
        rows = frappe.get_all(
            "POS Receipt",
            filters={"pos_register": self.pos_register, "receipt_status": "offline_pending", "name": ["!=", self.name or ""]},
            fields=["posting_date", "posting_time", "fiscal_datetime"],
            ignore_permissions=True,
        )
        moments = [
            get_datetime(r.fiscal_datetime or f"{getdate(r.posting_date)} {r.posting_time or '00:00:00'}") for r in rows
        ]
        return min(moments) if moments else None

    def check_offline(self):
        if self.fiscal_mode != "offline" or not self.pos_register:
            return
        before = self.get_doc_before_save()
        if before is not None and before.get("fiscal_mode") == "offline":
            return
        device = frappe.db.get_value("POS Register", self.pos_register, "fiscal_device")
        values = (
            frappe.db.get_value("Fiscal Device Setting", device, ["allow_offline", "offline_limit_hours"], as_dict=True)
            if device
            else None
        )
        if not values or not values.allow_offline:
            frappe.throw(_(OFFLINE_NOT_ALLOWED))
        limit = values.offline_limit_hours
        started = self._offline_started_at()
        if limit and started and now_datetime() > add_to_date(started, hours=limit):
            frappe.throw(_(OFFLINE_TOO_LONG).format(limit))

    def check_fiscalized_unchanged(self):
        """After fiscalization only the allowed fields change."""
        before = self.get_doc_before_save()
        if self.is_new() or before is None or before.get("receipt_status") not in FISCAL_STATUSES:
            return
        meta = frappe.get_meta(self.doctype)
        for field in meta.fields:
            name = field.fieldname
            if name in FISCAL_WRITABLE or name in SYSTEM_FIELDS:
                continue
            if field.fieldtype == "Table":
                if self._table_changed(field, before):
                    frappe.throw(_(FISCALIZED_IMMUTABLE))
            elif self._differs(before.get(name), self.get(name)):
                frappe.throw(_(FISCALIZED_IMMUTABLE))

    @staticmethod
    def _differs(old, new) -> bool:
        if old in (None, "") and new in (None, ""):
            return False
        if isinstance(old, (int, float)) or isinstance(new, (int, float)):
            return flt(old, 6) != flt(new, 6)
        return str(old) != str(new)

    def _table_changed(self, field, before) -> bool:
        old_rows, new_rows = before.get(field.fieldname) or [], self.get(field.fieldname) or []
        if len(old_rows) != len(new_rows):
            return True
        columns = [f.fieldname for f in frappe.get_meta(field.options).fields if f.fieldtype not in ("Table",)]
        return any(self._differs(o.get(c), n.get(c)) for o, n in zip(old_rows, new_rows) for c in columns)

    def fiscalize(self) -> dict:
        """«Фіскалізувати» / «Повторити» (ROZ-080, А4): see `beeone_app.retail.fiscalization.fiscalize`."""
        from beeone_app.retail.fiscalization import fiscalize

        return fiscalize(self.name)

    def make_movements(self):
        # ROZ-083: «Запаси» and «Запаси на складах» (expense); ROZ-084: «Серійні номери», «Продажі»; ROZ-085: «Гроші в касах РРО», «Розрахунки з еквайрерами»; ROZ-086: «Книга обліку доходів і витрат»; the rest are later tasks
        result = {
            **posting_stock.collect(self),
            **posting_sales.collect(self),
            **posting_cash.collect(self),
            **posting_book.collect(self),
        }
        if result:
            # УП-РЧ-1…3: the amounts are those of «Продажі», «Запаси» and the money registers
            from beeone_app.finance.management_postings import retail_entries, retail_income_expense

            result["Management Entry"] = retail_entries(self, result)
            result["Income Expense"] = retail_income_expense(self, result["Management Entry"])
        return result

    def check_balances(self):
        # ROZ-083: the quantity in «Запаси» must not become negative unless the register allows it
        posting_stock.check_balances(self, self._collect_movements())
