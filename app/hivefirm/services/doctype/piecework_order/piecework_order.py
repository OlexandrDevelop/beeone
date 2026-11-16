# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Piecework Order document (ROB-008): structure, numbering, checks, totals.

Register movements, the payroll accrual link and employee checks are added with the objects they need.
"""

import frappe
from frappe import _
from frappe.utils import flt

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ВН"


class PieceworkOrder(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_enabled()
        self.check_department()
        self.check_state()
        self.check_rows()
        self.recalculate()

    def before_submit(self):
        if not self.works:
            frappe.throw(_("Не заповнено список „Роботи“"))

    def check_enabled(self):
        if not (
            frappe.db.get_single_value("HiveFirm Settings", "use_piecework")
            and frappe.db.get_single_value("HiveFirm Settings", "use_payroll")
        ):
            frappe.throw(_("Відрядні наряди вимкнено в налаштуваннях обліку"))

    def check_department(self):
        if self.department and frappe.db.get_value("Business Unit", self.department, "unit_type") != "department":
            frappe.throw(_("Структурна одиниця „{0}“ не є підрозділом").format(self.department))

    def check_state(self):
        if self.is_new():
            self.state = "done"
        elif self.has_value_changed("state"):
            frappe.throw(_("Стан відрядного наряду змінюється лише нарахуванням зарплати"))

    def check_rows(self):
        for row in self.works:
            if flt(row.qty) <= 0:
                frappe.throw(_("Кількість у рядку {0} має бути більшою за нуль").format(row.idx))
            if flt(row.rate) < 0:
                frappe.throw(_("Розцінка в рядку {0} не може бути від'ємною").format(row.idx))
            item_type = frappe.db.get_value("Item", row.item, "item_type")
            if item_type not in ("work", "service", "operation"):
                frappe.throw(
                    _("Номенклатура „{0}“ (рядок {1}) не є роботою чи операцією").format(row.item, row.idx)
                )
            self.check_row_uom(row)

    def check_row_uom(self, row):
        if not row.uom:
            return
        if row.uom == frappe.db.get_value("Item", row.item, "stock_uom"):
            return
        if frappe.db.exists("Item UOM", {"item": row.item, "uom": row.uom, "disabled": 0}):
            return
        frappe.throw(
            _("Одиниця „{0}“ не належить номенклатурі „{1}“ (рядок {2})").format(row.uom, row.item, row.idx)
        )

    def recalculate(self):
        total = 0
        for row in self.works:
            row.amount = round(flt(row.qty) * flt(row.rate), 2)
            total += row.amount
        self.total_amount = round(total, 2)
