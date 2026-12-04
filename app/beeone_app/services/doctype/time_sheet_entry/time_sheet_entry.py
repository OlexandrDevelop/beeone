# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Time Sheet Entry document (ROB-007): structure, numbering, checks, totals.

Source: docs/роботи-і-послуги/облік-робочого-часу.md (Перевірки при записі і проведенні, Рухи по регістрах).
ROB-012: one receipt per row of the table «Час» into the register «Worked Time Register»; unposting and editing in
place are guarded by the payroll and period checks below.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, formatdate, get_first_day, getdate, nowdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.payroll.doctype.employee.employee import _own_card_only
from beeone_app.payroll.employee_history import current_fields, state_on

DEFAULT_PREFIX = "ОЧ"
PERIOD_MESSAGE = "Дата документа в закритому періоді"
REGISTER = "Worked Time Register"
MOVEMENT_REGISTERS = [REGISTER]
WORKED_TIME_KINDS_HOURLY = "hourly"
HEADER_REQUIRED = (("organization", "Організація"), ("employee", "Співробітник"), ("department", "Підрозділ"))


def ensure_movement_registers():
    """Declare the register the document writes (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Time Sheet Entry")
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Time Sheet Entry", wanted)


def on_doctype_update():
    ensure_movement_registers()


def permission_query_conditions(user=None):
    """The employee role without a wider role sees only documents of its own employee."""
    user = user or frappe.session.user
    if _own_card_only(user):
        return (
            "`tabTime Sheet Entry`.`employee` in "
            f"(select `name` from `tabEmployee` where `user` = {frappe.db.escape(user)})"
        )
    return ""


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if _own_card_only(user) and doc.get("employee"):
        return frappe.db.get_value("Employee", doc.get("employee"), "user") == user
    return True


class TimeSheetEntry(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        try:
            self.check_enabled()
            self.check_header()
            self.check_employee()
            self.check_department()
            self.check_rows()
        except frappe.ValidationError:
            # a rejected save must not make the loaded copy look stale when the user corrects it and saves again
            if self.get("_original_modified"):
                self.modified = self._original_modified
            raise
        self.recalculate()

    def before_submit(self):
        ensure_movement_registers()
        if not self.entries:
            frappe.throw(_("Не заповнено список „Час“"))
        self.check_period_open()
        self.check_employee_working_on_dates()
        self.check_daily_hours()
        self.check_payroll_free(self.work_dates())

    def before_cancel(self):
        self.check_period_open()
        self.check_payroll_free(self.work_dates())

    def before_update_after_submit(self):
        # editing a posted document in place = repost (П17): paid dates and hours stay untouched
        self.check_period_open()
        old = self.get_doc_before_save()
        old_dates = {getdate(r.work_date) for r in old.entries if r.work_date} if old else set()
        self.check_payroll_free(old_dates | set(self.work_dates()))
        self.check_employee_working_on_dates()
        self.check_daily_hours()

    def make_movements(self):
        """One receipt of the worked time per row of «Час»; the dimension «Order» is a Customer Order."""
        item_of = {}
        rows = []
        for row in self.entries:
            if row.work_kind not in item_of:
                item_of[row.work_kind] = frappe.db.get_value("Work Kind", row.work_kind, "item")
            rows.append(
                {
                    "organization": self.organization,
                    "employee": self.employee,
                    "department": self.department,
                    "record_kind": WORKED_TIME_KINDS_HOURLY,
                    "work_kind": row.work_kind,
                    "item": item_of[row.work_kind] or None,
                    "order_type": "Customer Order" if row.customer_order else None,
                    "order": row.customer_order or None,
                    "posting_date": row.work_date,
                    "hours": flt(row.hours),
                    "is_billable": 1 if row.is_billable else 0,
                    "direction": "receipt",
                }
            )
        return {REGISTER: rows}

    def work_dates(self):
        return sorted({getdate(r.work_date) for r in self.entries if r.work_date})

    def check_header(self):
        for fieldname, label in HEADER_REQUIRED:
            if not self.get(fieldname):
                frappe.throw(_("Не заповнено поле „{0}“").format(_(label)))

    def check_employee(self):
        message = _("Співробітник „{0}“ не працює в організації на дату документа").format(self.employee)
        if frappe.db.get_value("Employee", self.employee, "organization") != self.organization:
            frappe.throw(message)
        state = state_on(self.employee, self.posting_date or nowdate())
        if state and not state["is_working"]:
            frappe.throw(message)
        if _own_card_only(frappe.session.user):
            if frappe.db.get_value("Employee", self.employee, "user") != frappe.session.user:
                frappe.throw(_("Недостатньо прав для обліку часу інших співробітників"))

    def check_period_open(self):
        from frappe.beeone.registers import posting

        for day in [getdate(self.posting_date)] + self.work_dates()[:1]:
            probe = frappe._dict(doctype=self.doctype, organization=self.organization, posting_date=day)
            if posting.period_locked(probe):
                frappe.throw(_(PERIOD_MESSAGE))

    def check_employee_working_on_dates(self):
        for row in self.entries:
            state = state_on(self.employee, row.work_date)
            if not state or not state["is_working"]:
                frappe.throw(
                    _("Співробітник не працює на {0} (рядок {1})").format(formatdate(row.work_date), row.idx)
                )

    def check_daily_hours(self):
        """Σ hours of the employee per day, with this and the other posted documents, is at most 24."""
        totals = {}
        for row in self.entries:
            day = getdate(row.work_date)
            totals[day] = totals.get(day, 0) + flt(row.hours)
        for day, own in sorted(totals.items()):
            other = frappe.db.sql(
                """select coalesce(sum(r.hours), 0) from `tabTime Sheet Entry Row` r
                join `tabTime Sheet Entry` d on d.name = r.parent
                where d.docstatus = 1 and d.employee = %s and d.name != %s and r.work_date = %s""",
                (self.employee, self.name or "", day),
            )[0][0]
            if flt(own) + flt(other) > 24:
                frappe.throw(_("Понад 24 години за {0}").format(formatdate(day)))

    def check_payroll_free(self, dates):
        """Hours of a month already included in a posted payroll accrual (hourly row) of the employee stay untouched."""
        if not dates:
            return
        months = tuple({get_first_day(d) for d in dates})
        found = frappe.db.sql(
            """select a.name from `tabPayroll Accrual` a
            join `tabPayroll Accrual Item` i on i.parent = a.name
            join `tabEarning Deduction Kind` k on k.name = i.earning_kind
            where a.docstatus = 1 and a.organization = %s and a.pay_period in %s
            and i.employee = %s and k.calc_method = 'hourly' limit 1""",
            (self.organization, months, self.employee),
        )
        if found:
            frappe.throw(_("Час уже включено в нарахування зарплати {0}").format(found[0][0]))

    def check_enabled(self):
        if not frappe.db.get_single_value("BeeOne Settings", "use_time_tracking"):
            frappe.throw(_("Облік робочого часу вимкнено в налаштуваннях обліку"))

    def check_department(self):
        if self.department and frappe.db.get_value("Business Unit", self.department, "unit_type") != "department":
            frappe.throw(_("Структурна одиниця „{0}“ не є підрозділом").format(self.department))

    def check_rows(self):
        today = getdate(nowdate())
        for row in self.entries:
            if not row.work_date:
                frappe.throw(_("Не заповнено поле „{0}“").format(_("Дата роботи")))
            if getdate(row.work_date) > add_days(today, 1):
                frappe.throw(_("Дата роботи в рядку {0} пізніша за завтрашню").format(row.idx))
            hire_date = current_fields(self.employee, row.work_date)["hire_date"]
            if hire_date and getdate(row.work_date) < getdate(hire_date):
                frappe.throw(_("Дата роботи в рядку {0} раніша за дату прийому співробітника").format(row.idx))
            self.check_order(row)
            if not 0 < flt(row.hours) <= 24:
                frappe.throw(_("Години в рядку {0} мають бути більшими за нуль і не більшими за 24").format(row.idx))
            if frappe.db.get_value("Work Kind", row.work_kind, "is_group"):
                frappe.throw(_("Вид робіт „{0}“ (рядок {1}) — група").format(row.work_kind, row.idx))
            if not row.customer_order:
                row.is_billable = 0

    def check_order(self, row):
        if not row.customer_order:
            return
        organization, order_state = frappe.db.get_value(
            "Customer Order", row.customer_order, ["organization", "order_state"]
        ) or (None, None)
        state_group = frappe.db.get_value("Customer Order State", order_state, "state_group") if order_state else None
        if state_group in ("completed", "canceled") or organization != self.organization:
            frappe.throw(_("Замовлення „{0}“ закрите для обліку часу").format(row.customer_order))

    def recalculate(self):
        self.total_hours = round(sum(flt(row.hours) for row in self.entries), 2)
