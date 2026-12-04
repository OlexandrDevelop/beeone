# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Register (ROZ-003): retail cash register of a store with its cashiers table.

Single source of truth: docs/роздріб/каси-рро.md.
Header defaults and choice checks: pos_register_form.py (ROZ-040, ROZ-041); the write checks are here (ROZ-042).
"""

import frappe
from frappe import _

from beeone_app.company.settings import get_setting
from beeone_app.company.utils import next_code
from beeone_app.core.catalog import HiveFirmCatalog

UNCLOSED_STATES = ("open", "closing", "close_error")
HEAD_ROLE = "Керівник"
CASHIER_ROLE = "Касир"
WIDE_ROLES = {"Адміністратор", "Бухгалтер-обліковець", "Керівник", "System Manager"}
LIST_STATES = ("open", "closing", "close_error")


def shift_state_of(pos_register) -> str:
    """State of the latest shift of the register (ROZ-044), `closed` when it has no shifts."""
    state = frappe.db.get_value(
        "POS Shift",
        {"pos_register": pos_register},
        "shift_state",
        order_by="posting_date desc, posting_time desc, creation desc",
    )
    return state or "closed"


@frappe.whitelist()
def shift_states_of(registers=None):
    """`{register: state}` for the list: `open` / `closing` / `close_error`, otherwise `closed` (one query)."""
    registers = frappe.parse_json(registers) if isinstance(registers, str) else registers
    registers = list(registers or [])
    if not registers:
        return {}
    shifts = frappe.get_all(
        "POS Shift",
        filters={"pos_register": ["in", registers]},
        fields=["pos_register", "shift_state"],
        order_by="posting_date desc, posting_time desc, creation desc",
    )
    result = {name: "closed" for name in registers}
    seen = set()
    for shift in shifts:
        if shift.pos_register not in seen:
            seen.add(shift.pos_register)
            result[shift.pos_register] = shift.shift_state if shift.shift_state in LIST_STATES else "closed"
    return result


def _own_only(user) -> bool:
    """A cashier without a wide role sees only the registers where they are in the «Касири» table."""
    if not user or user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return CASHIER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_registers(user) -> list[str]:
    return frappe.get_all("POS Register Cashier", filters={"user": user, "parenttype": "POS Register"}, pluck="parent", ignore_permissions=True)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if not _own_only(user):
        return ""
    names = _own_registers(user)
    if not names:
        return "1=0"
    return "`tabPOS Register`.`name` in ({})".format(", ".join(frappe.db.escape(n) for n in names))


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_only(user):
        return True
    return doc.get("name") in _own_registers(user)


class POSRegister(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype, digits=9)
        self.name = self.code

    def validate(self):
        self._check_title()
        self._check_organization_locked()
        self._check_open_shift()
        self._check_required()
        self._check_negative_stock_right()
        super().validate()
        # `disabled` is the docs identifier of the deletion mark: keep it as a mirror
        self.disabled = 1 if self.deletion_mark else 0

    def _stored(self, *fields):
        if self.is_new():
            return None
        return frappe.db.get_value(self.doctype, self.name, list(fields), as_dict=True)

    def _has_shifts(self, unclosed_only=False):
        if self.is_new():
            return False
        filters = {"pos_register": self.name}
        if unclosed_only:
            filters["shift_state"] = ["in", list(UNCLOSED_STATES)]
        return bool(frappe.db.exists("POS Shift", filters))

    def _check_title(self):
        self.title = (self.title or "").strip()
        if not self.title:
            frappe.throw(_("Не заповнено поле „Найменування“"), frappe.MandatoryError)
        if self.deletion_mark:
            return
        filters = {"title": self.title, "organization": self.organization, "deletion_mark": 0, "name": ["!=", self.name or ""]}
        if frappe.db.exists(self.doctype, filters):
            frappe.throw(_("Каса РРО „{0}“ уже існує").format(self.title))

    def _check_organization_locked(self):
        stored = self._stored("organization")
        if stored and stored.organization != self.organization and self._has_shifts():
            frappe.throw(_("Організація не змінюється: за касою є зміни"))

    def _check_open_shift(self):
        if self.is_new() or not self._has_shifts(unclosed_only=True):
            return
        stored = self._stored("warehouse", "fiscal_device")
        if stored.warehouse != self.warehouse:
            frappe.throw(_("Закрийте зміну перед зміною складу"))
        if stored.fiscal_device != self.fiscal_device:
            frappe.throw(_("Закрийте зміну перед зміною пристрою"))
        if self.deletion_mark:
            frappe.throw(_("Спершу закрийте зміну"))

    def _check_required(self):
        currency = get_setting("accounting_currency")
        if self.currency and currency and self.currency != currency:
            frappe.throw(_("Каса РРО працює тільки в національній валюті"))
        if not self.price_type:
            frappe.throw(_("Вид цін не може бути порожнім"), frappe.MandatoryError)
        if not self.retail_customer or not self.retail_contract:
            frappe.throw(_("Для каси не задано контрагента / договір роздрібного покупця"), frappe.MandatoryError)
        if not self.business_line:
            frappe.throw(_("Не заповнено поле „Напрям діяльності“"), frappe.MandatoryError)

    def _check_negative_stock_right(self):
        stored = self._stored("allow_negative_stock")
        before = int(stored.allow_negative_stock or 0) if stored else 0
        if before == int(self.allow_negative_stock or 0):
            return
        if frappe.session.user == "Administrator" or HEAD_ROLE in frappe.get_roles():
            return
        frappe.throw(_("Дозвіл продажу з від'ємним залишком змінює лише керівник"), frappe.PermissionError)
