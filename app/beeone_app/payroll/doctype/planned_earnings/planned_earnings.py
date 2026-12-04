# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the independent periodic information register Planned Earnings (ZAR-034).

Single source of truth: docs/зарплата/планові-нарахування.md. The form behaviour and the checks of the fields
belong to ZAR-035 and ZAR-036.
"""

import frappe
from frappe import _
from frappe.model.document import Document


def ensure_register():
    """Ensure the platform Register document and the unique (employee, earning_kind, period) index exist."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    fields = [
        {"doctype": "Register Field", "fieldname": "employee", "role": "Dimension"},
        {"doctype": "Register Field", "fieldname": "earning_kind", "role": "Dimension"},
        {"doctype": "Register Field", "fieldname": "is_active", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "percent", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "cost_department", "role": "Attribute"},
        {"doctype": "Register Field", "fieldname": "business_line", "role": "Attribute"},
        {"doctype": "Register Field", "fieldname": "income_expense_item", "role": "Attribute"},
    ]
    values = {
        "register_kind": "Information: Periodic",
        "date_field": "period",
        "registrar_field": None,
        "totals": "None",
    }

    if not frappe.db.exists("Register", "Planned Earnings"):
        reg = frappe.get_doc(
            {"doctype": "Register", "register_doctype": "Planned Earnings", **values, "fields": fields}
        )
        reg.flags.ignore_validate = True
        reg.insert(ignore_permissions=True)
    else:
        reg = frappe.get_doc("Register", "Planned Earnings")
        reg.update(values)
        reg.set("fields", fields)
        reg.flags.ignore_validate = True
        reg.save(ignore_permissions=True)

    _ensure_indexes(reg)
    _clear_register_cache()


def _ensure_indexes(reg):
    if frappe.db.table_exists("Planned Earnings"):
        frappe.db.sql_ddl(
            'CREATE UNIQUE INDEX IF NOT EXISTS "idx_planned_earnings_employee_kind_period" '
            'ON "tabPlanned Earnings" ("employee", "earning_kind", "period")'
        )
    try:
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
    except Exception:
        pass


def _clear_register_cache():
    try:
        from frappe.beeone.registers.meta import clear_cache

        clear_cache()
    except Exception:
        pass


def after_doctype_insert():
    ensure_register()


def on_doctype_update():
    ensure_register()


class PlannedEarnings(Document):
    def validate(self):
        self.check_kind()
        self.check_working()
        self.check_unique()
        self.check_values()
        self.check_expense_attributes()
        if not self.is_active:
            self.amount = 0
            self.percent = 0

    def check_kind(self):
        from beeone_app.payroll.doctype.planned_earnings.planned_earnings_form import choose_kind

        if not self.earning_kind:
            return
        filters = dict(choose_kind(self) or {})
        filters["name"] = self.earning_kind
        if self.earning_kind == "ssc" or not frappe.db.exists("Earning Deduction Kind", filters):
            title = frappe.db.get_value("Earning Deduction Kind", self.earning_kind, "title") or self.earning_kind
            frappe.throw(_("Вид „{0}“ не може бути плановим нарахуванням").format(title))

    def check_working(self):
        """The date must fall into a working period of the employee (Employee History); no history = no check."""
        from beeone_app.payroll.employee_history import history, state_on

        if not (self.employee and self.period) or not history(self.employee):
            return
        state = state_on(self.employee, self.period)
        if not state or not state["is_working"]:
            frappe.throw(_("Дата запису поза періодом роботи співробітника"))

    def check_values(self):
        from beeone_app.payroll.doctype.planned_earnings.planned_earnings_form import (
            AMOUNT_REQUIRED_METHODS,
            PERCENT_METHODS,
        )

        if (self.amount or 0) < 0:
            frappe.throw(_("Сума не може бути від'ємною"))
        if not self.is_active:
            return
        percent = self.percent or 0
        if percent < 0 or percent > 100:
            frappe.throw(_("Відсоток поза діапазоном 0…100"))
        if not self.earning_kind:
            return
        title, method = frappe.db.get_value("Earning Deduction Kind", self.earning_kind, ["title", "calc_method"])
        if method in AMOUNT_REQUIRED_METHODS and not (self.amount or 0) > 0:
            frappe.throw(_("Вкажіть суму для виду „{0}“").format(title))
        if method in PERCENT_METHODS and not percent > 0:
            frappe.throw(_("Вкажіть відсоток для виду „{0}“").format(title))

    def check_expense_attributes(self):
        if self.cost_department:
            unit_type, marked = frappe.db.get_value(
                "Business Unit", self.cost_department, ["unit_type", "deletion_mark"]
            )
            if unit_type != "department" or marked:
                frappe.throw(_("Підрозділ витрат має бути підрозділом"))
        if self.business_line and frappe.db.get_value("Business Line", self.business_line, "deletion_mark"):
            frappe.throw(_("Напрям діяльності позначено на видалення"))
        if self.income_expense_item:
            title, kind = frappe.db.get_value(
                "Income Expense Item", self.income_expense_item, ["title", "item_kind"]
            )
            if kind != "expense":
                frappe.throw(_("Стаття „{0}“ не є статтею витрат").format(title or self.income_expense_item))

    def check_unique(self):
        existing = frappe.db.exists(
            "Planned Earnings",
            {
                "employee": self.employee,
                "earning_kind": self.earning_kind,
                "period": self.period,
                "name": ["!=", self.name or ""],
            },
        )
        if existing:
            frappe.throw(_("На цю дату вже є запис"))

    def on_doctype_update(self):
        ensure_register()
