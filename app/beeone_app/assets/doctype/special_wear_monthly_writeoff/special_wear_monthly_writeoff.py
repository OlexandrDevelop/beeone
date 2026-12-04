# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Special Wear Monthly Writeoff document, «Списання вартості спецодягу за місяць» (MAI-048): structure, numbering, rights.

Header behavior is in special_wear_monthly_writeoff_form.py (MAI-073); checks: end of month and one posted document per
organization and month (MAI-073). The calculation (А1, MAI-049) is in beeone_app.assets.special_wear.
Movements of the register «Спецодяг в експлуатації», `months_done` and the cancel check are MAI-074.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.assets.doctype.special_wear_monthly_writeoff import special_wear_monthly_writeoff_form as form
from beeone_app.assets import special_wear
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Special Wear Monthly Writeoff"
DEFAULT_PREFIX = "ВС"
REGISTERS = ["Special Wear In Use"]


class SpecialWearMonthlyWriteoff(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        self.check_month_end()

    def before_submit(self):
        self.check_one_per_month()
        self.fill()

    def before_cancel(self):
        self.check_can_cancel()

    def before_update_after_submit(self):
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw(_("Дата документа в закритому періоді"))

    def _post_movements(self):
        ensure_movement_registers()
        super()._post_movements()

    def make_movements(self):
        """Only the expense of `unexpensed` by `amount` (quantity and cost 0); `months_done` of the lot is set to `k`.

        No management movements. The lot attributes are taken from the register on the end of the month.
        """
        from beeone_app.assets import special_wear

        lots = {lot["issue_line"]: lot for lot in special_wear.even_lots(getdate(self.posting_date), self.organization)}
        rows = []
        for row in self.get("lines") or []:
            lot = lots.get(row.issue_line) or {}
            rows.append(
                {
                    "organization": self.organization,
                    "employee": lot.get("employee"),
                    "department": lot.get("department"),
                    "item": row.item,
                    "issue_line": row.issue_line,
                    "quantity": 0,
                    "cost": 0,
                    "unexpensed": -flt(row.amount, 2),
                    "writeoff_method": lot.get("writeoff_method"),
                    "useful_life_months": lot.get("useful_life_months") or 0,
                    "months_done": int(row.months_done or 0),
                    "income_expense_item": lot.get("income_expense_item"),
                    "line_no": row.idx,
                    "direction": "expense",
                }
            )
        return {special_wear.REGISTER: rows}

    def check_balances(self):
        """`unexpensed` of the lots may not go below 0."""
        from beeone_app.assets import special_wear

        special_wear.check_special_wear(self, self._collect_movements())

    def check_can_cancel(self):
        """Not allowed while a return, write-off or the write-off of a later month touches the lots."""
        from beeone_app.assets import special_wear

        lots = list({row.issue_line for row in self.get("lines") or []})
        if not lots:
            return
        later = frappe.get_all(
            special_wear.REGISTER,
            filters={
                "issue_line": ["in", lots],
                "registrar": ["!=", self.name],
                "registrar_type": ["!=", special_wear.ISSUE],
                "posting_date": [">=", getdate(self.posting_date)],
            },
            fields=["posting_date", "posting_time"],
            ignore_permissions=True,
        )
        own = (str(self.posting_date)[:10], str(self.get("posting_time") or "00:00:00"))
        for m in later:
            if (str(m.posting_date)[:10], str(m.posting_time or "00:00:00")) >= own:
                frappe.throw(
                    _("Документ не можна скасувати: за цими передачами вже є пізніші документи. Спочатку скасуйте їх"),
                    frappe.ValidationError,
                )

    @frappe.whitelist()
    def fill(self):
        """Fill «Розрахунок» and `total_amount` by А1 (on posting and by the command «Заповнити»)."""
        if not self.posting_date or not self.organization:
            return self
        self.check_month_end()
        return special_wear.fill_monthly(self)

    def check_month_end(self):
        if self.posting_date and getdate(self.posting_date) != form.month_end(self.posting_date):
            frappe.throw(_("Списання вартості виконується на кінець місяця"), frappe.ValidationError)

    def check_one_per_month(self):
        if not self.posting_date or not self.organization:
            return
        first = getdate(self.posting_date).replace(day=1)
        other = frappe.db.get_value(
            DOCTYPE,
            {
                "docstatus": 1,
                "organization": self.organization,
                "posting_date": ["between", [first, form.month_end(self.posting_date)]],
                "name": ["!=", self.name],
            },
            "name",
        )
        if other:
            frappe.throw(
                _("За {0} списання вартості вже проведено: {1}").format(form.month_label(self.posting_date), other),
                frappe.ValidationError,
            )


def ensure_movement_registers():
    """Declare the register the document writes (idempotent)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    if not all(frappe.db.exists("Register", name) for name in REGISTERS):
        return
    if meta.movement_registers(DOCTYPE) == REGISTERS:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, REGISTERS)


def on_doctype_update():
    ensure_movement_registers()
