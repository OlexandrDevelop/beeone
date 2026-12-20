# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Special Wear Issue document, «Передача спецодягу в експлуатацію» (MAI-037): structure, numbering, rights.

The checks on save and posting are MAI-038; the field behavior is in special_wear_issue_form.py. The cost of the rows
(А1), the movements and the cancel check are MAI-039 (the logic is in beeone_app/assets/special_wear.py).
"""

import frappe
from frappe import _
from frappe.utils import flt, formatdate, getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Special Wear Issue"
DEFAULT_PREFIX = "ПЕ"
EXPENSE_ACCOUNTS = ("23", "91", "92", "93")
ITEM_ACCOUNT = "22"
MAX_USEFUL_LIFE = 12


class SpecialWearIssue(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        self.check_writeoff_method()
        self.check_warehouse()
        self.check_recipient()
        self.check_useful_life()
        self.check_expense_item()
        self.check_rows()

    def before_submit(self):
        if not self.get("items"):
            frappe.throw(_("Заповніть табличну частину „Спецодяг і спецоснащення“"), frappe.ValidationError)
        ensure_movement_registers()

    def before_cancel(self):
        from beeone_app.assets import special_wear

        special_wear.check_can_cancel(self)

    def before_update_after_submit(self):
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw(_("Дата документа в закритому періоді"))

    def make_movements(self):
        from beeone_app.assets import special_wear

        # the cost is already in the rows: set by `_post_movements`, stored for the checks that follow
        return special_wear.issue_movements(self)

    _costs = None

    def _post_movements(self):
        from beeone_app.assets import special_wear

        # А1: the cost is taken before the stock is reduced by this document, and kept for the rows and the movements
        self._costs = special_wear.calculate_costs(self)
        special_wear.apply_costs(self, self._costs)
        try:
            super()._post_movements()
        finally:
            self._costs = None

    def check_balances(self):
        """Stock and bin balances as for every expense of a warehouse; the lots of the register may not go below 0."""
        from beeone_app.assets import special_wear
        from beeone_app.inventory import balances

        movements = self._collect_movements()
        if self.docstatus != 2:
            balances.check_stock(self, movements)
            balances.check_bin_stock(self, movements)
        special_wear.check_special_wear(self, movements)

    def check_warehouse(self):
        if not self.warehouse or not frappe.get_meta("Business Unit").has_field("organization"):
            return
        owner = frappe.db.get_value("Business Unit", self.warehouse, "organization")
        if owner and self.organization and owner != self.organization:
            frappe.throw(_("Склад {0} належить іншій організації").format(self.warehouse), frappe.ValidationError)

    def check_recipient(self):
        if self.recipient_type == "employee":
            if not self.employee:
                frappe.throw(_("Вкажіть працівника"), frappe.ValidationError)
            if not self._employee_works():
                title = frappe.db.get_value("Employee", self.employee, "title") or self.employee
                date = formatdate(self.posting_date, "dd.mm.yyyy")
                frappe.throw(_("Працівник {0} не працює в організації на {1}").format(title, date), frappe.ValidationError)
        if not self.department:
            frappe.throw(_("Вкажіть підрозділ"), frappe.ValidationError)

    def _employee_works(self):
        """The employee is in the organization and employed on the date of the document (HR data)."""
        from beeone_app.payroll import employee_history

        date = getdate(self.posting_date)
        values = frappe.db.get_value(
            "Employee", self.employee, ["organization", "hire_date", "dismissal_date"], as_dict=True
        )
        if not values or (values.organization and self.organization and values.organization != self.organization):
            return False
        state = employee_history.state_on(self.employee, date)
        if state is not None:
            return bool(state["is_working"])
        if values.hire_date and getdate(values.hire_date) > date:
            return False
        return not (values.dismissal_date and getdate(values.dismissal_date) < date)

    def check_writeoff_method(self):
        """T-3042 (П(С)БО 9 п. 25): малоцінні швидкозношувані предмети (рах. 22), включно зі спецодягом, при передачі в
        експлуатацію списуються на витрати повністю — «100 % при передачі»; далі лише кількісний облік за місцями експлуатації і
        відповідальними (регістр «Спецодяг в експлуатації», позабалансовий 029). «50 % + 50 %» і «Рівномірно» лишаються для
        партій документів, проведених раніше (вони доходять свого строку через 39 і документи «Списання вартості»)."""
        if self.writeoff_method in (None, "", "at_once") or frappe.flags.get("in_migration_utp"):
            return
        before = self.get_doc_before_save()
        if before and before.docstatus == 1:
            return
        frappe.throw(
            _("Спецодяг при передачі в експлуатацію списується на витрати повністю (П(С)БО 9 п. 25): оберіть спосіб „100 % при передачі“"),
            frappe.ValidationError,
        )

    def check_useful_life(self):
        if self.writeoff_method != "even":
            return
        months = self.useful_life_months or 0
        if months <= 0:
            frappe.throw(_("Вкажіть строк корисного використання в місяцях"), frappe.ValidationError)
        if months > MAX_USEFUL_LIFE:
            frappe.throw(
                _("Строк понад 12 місяців: оформіть предмет як МНМА документом „Прийняття до обліку майна“"),
                frappe.ValidationError,
            )

    def check_expense_item(self):
        from beeone_app.ledger.resolver import account_for

        if not self.income_expense_item:
            return
        account = account_for(
            "income_expense", self.organization, self.income_expense_item, warehouse=self.department
        ).account
        if not any(str(account).startswith(prefix) for prefix in EXPENSE_ACCOUNTS):
            title = frappe.db.get_value("Income Expense Item", self.income_expense_item, "title")
            frappe.throw(
                _("Стаття {0} не підходить для списання спецодягу: рахунок {1}").format(title or self.income_expense_item, account),
                frappe.ValidationError,
            )

    def check_rows(self):
        from beeone_app.ledger.resolver import account_for

        for row in self.get("items") or []:
            if row.item:
                item_type, is_group, title, uom = frappe.db.get_value(
                    "Item", row.item, ["item_type", "is_group", "item_name", "stock_uom"]
                ) or (None, 0, row.item, None)
                if is_group or item_type != "stock":
                    frappe.throw(_("Рядок {0}: {1} не є запасом").format(row.idx, title or row.item), frappe.ValidationError)
                account = account_for("stock", self.organization, row.item, warehouse=self.warehouse).account
                # the 1С history: the item was on 22 by the account settings of 1С, the entries are the ones of 1С
                if not str(account).startswith(ITEM_ACCOUNT) and not frappe.flags.get("in_migration_utp"):
                    frappe.throw(
                        _("Рядок {0}: {1} не обліковується на рахунку 22").format(row.idx, title or row.item),
                        frappe.ValidationError,
                    )
                row.uom = uom
            if flt(row.quantity) <= 0:
                frappe.throw(_("Рядок {0}: кількість має бути більше нуля").format(row.idx), frappe.ValidationError)


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps the registers already declared)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    from beeone_app.assets import special_wear

    wanted_registers = special_wear.ISSUE_REGISTERS
    if not all(frappe.db.exists("Register", name) for name in wanted_registers):
        return
    current = meta.movement_registers(DOCTYPE)
    wanted = wanted_registers + [name for name in current if name not in wanted_registers]
    if current == wanted:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()
