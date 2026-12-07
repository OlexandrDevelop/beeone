# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Hire Transfer Dismissal document (ZAR-020): structure, numbering and rights.

Header behaviour is in hire_transfer_dismissal_form.py (ZAR-021), rows ZAR-022/023, checks ZAR-024, movements ZAR-025, cancellation ZAR-026 (dependent_documents.py).
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "КП"
HISTORY = "Employee History"
HISTORY_VALUES = ("department", "position", "work_schedule", "employment_type")

HEADER_LABELS = {"operation_kind": "Вид операції", "organization": "Організація"}
ADULT_AGE = 16
MIN_AGE = 14

# ZAR-076 plugs the «accruals after the dismissal date» check in here: functions (doc, row) that throw on a violation
HR_DISMISSAL_CHECKS: list = []


def check_no_later_accruals(doc, row):
    """ZAR-076: no posted accrual of the employee for a pay period starting after the month of the dismissal date."""
    from frappe.utils import add_months, get_first_day

    date = frappe.utils.getdate(row.get("effective_date") or doc.posting_date)
    next_month = add_months(get_first_day(date), 1)
    found = frappe.db.sql(
        """select 1 from `tabPayroll Accrual` a
        join `tabPayroll Accrual Item` i on i.parent = a.name and i.parenttype = 'Payroll Accrual' and i.parentfield = 'accruals'
        where a.docstatus = 1 and a.pay_period >= %s and i.employee = %s limit 1""",
        (next_month, row.employee),
    )
    if found:
        frappe.throw(_("Є нарахування за період після дати звільнення"))


if check_no_later_accruals not in HR_DISMISSAL_CHECKS:
    HR_DISMISSAL_CHECKS.append(check_no_later_accruals)


def ensure_movement_registers():
    """ZAR-025: declare the register the document writes (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Hire Transfer Dismissal")
    wanted = [HISTORY] + [name for name in current if name != HISTORY]
    if current == wanted or not frappe.db.exists("Register", HISTORY):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Hire Transfer Dismissal", wanted)


def on_doctype_update():
    ensure_movement_registers()


class HireTransferDismissal(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_header()
        from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import (
            fill_withholdings,
            validate_condition_columns,
            validate_earning_rows,
            validate_employee_rows,
            validate_ssc_rows,
        )

        # rows: the date defaults to the document date; employee checks (ZAR-022)
        for row in self.get("employees") or []:
            if not row.get("effective_date"):
                row.effective_date = self.posting_date
        validate_employee_rows(self)
        validate_condition_columns(self)
        validate_earning_rows(self)
        validate_ssc_rows(self)
        fill_withholdings(self)
        from beeone_app.payroll.vacation_balance import fill_dismissal

        fill_dismissal(self)

    def check_header(self):
        """Save: kind and organization are filled; the payroll option is on."""
        from beeone_app.company.settings import is_enabled

        for fieldname, label in HEADER_LABELS.items():
            if not self.get(fieldname):
                frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
        if not is_enabled("use_payroll"):
            frappe.throw(_("Зарплату вимкнено в налаштуваннях обліку"))

    def check_period_open(self):
        """Posting and unposting: neither the document date nor any effective date is in a closed period."""
        from beeone_app.company.policy import lock_date

        days = [self.posting_date] + [r.effective_date for r in self.get("employees") or []]
        for day in days:
            if day and lock_date(self.organization, day) is not None:
                frappe.throw(_("Дата документа в закритому періоді"))

    def check_posting(self):
        """Posting: rows exist; chronology; hire date against the start of accounting; age; dismissal extensions;
        the staffing table warning of a hire / transfer."""
        from beeone_app.company.settings import get_setting
        from beeone_app.payroll.employee_history import check_chronology

        rows = [r for r in self.get("employees") or [] if r.get("employee")]
        if not rows:
            frappe.throw(_("Не заповнено список „Співробітники“"))
        hire = self.operation_kind == "hire"
        dismissal = self.operation_kind == "dismissal"
        start = get_setting("accounting_start_date")
        for row in rows:
            date = frappe.utils.getdate(row.effective_date or self.posting_date)
            # a reposted document already has its own records in the history
            if not self.flags.reposting:
                check_chronology(row.employee, date, not dismissal, self.name)
            if hire:
                if start and date < frappe.utils.getdate(start):
                    frappe.throw(_("Дата прийому раніше за початок ведення обліку"))
                self.check_age(row, date)
            if dismissal:
                for check in HR_DISMISSAL_CHECKS:
                    check(self, row)
        if not dismissal:
            # T-2595: more staff units than the staffing table in force only warns (штатний-розпис.md)
            from beeone_app.payroll.staffing import warn_hr_document

            warn_hr_document(self)

    def check_age(self, row, date):
        """Hire: under 14 on the effective date is an error; 14-15 only warns."""
        individual = frappe.db.get_value("Employee", row.employee, "individual")
        birth = individual and frappe.db.get_value("Individual", individual, "birth_date")
        if not birth:
            return
        birth = frappe.utils.getdate(birth)
        age = date.year - birth.year - ((date.month, date.day) < (birth.month, birth.day))
        if age < MIN_AGE:
            frappe.throw(_("Вік особи менший за 14 років"))
        if age < ADULT_AGE:
            frappe.msgprint(_("Особі менше 16 років"), indicator="orange")

    def _check_before_post(self):
        self.check_period_open()
        self.check_posting()
        if self.flags.reposting:
            self.check_dependent_documents(reposting=True)
        super()._check_before_post()

    def repost(self):
        self.flags.reposting = True
        try:
            super().repost()
        finally:
            self.flags.reposting = False

    def _check_before_unpost(self):
        self.check_period_open()
        self.check_dependent_documents()
        self.check_compensation_not_accrued()
        super()._check_before_unpost()

    def check_compensation_not_accrued(self):
        """T-2560: the compensation and the severance pay of a dismissal are not in a posted Payroll Accrual yet."""
        if self.operation_kind != "dismissal":
            return
        for row in self.get("employees") or []:
            if not (row.get("employee") and (flt(row.get("compensation_amount")) or flt(row.get("severance_amount")))):
                continue
            month = frappe.utils.get_first_day(frappe.utils.getdate(row.effective_date or self.posting_date))
            found = frappe.db.sql(
                """select a.name from `tabPayroll Accrual` a
                join `tabPayroll Accrual Item` i on i.parent = a.name and i.parenttype = 'Payroll Accrual'
                where a.docstatus = 1 and a.organization = %s and a.pay_period = %s and i.employee = %s
                  and i.earning_kind in ('vacation_comp', 'severance_pay') limit 1""",
                (self.organization, month, row.employee),
            )
            if found:
                frappe.throw(_("Суми вже нараховано документом {0}").format(found[0][0]))

    def check_dependent_documents(self, reposting=False):
        """ZAR-026: the records written by this document cannot go (cancel) or move back (repost) under posted documents."""
        from beeone_app.payroll.dependent_documents import documents_after

        old: dict = {}
        for rec in frappe.get_all(
            HISTORY, filters={"basis_document": self.name}, fields=["employee", "period"], ignore_permissions=True
        ):
            day = frappe.utils.getdate(rec.period)
            old[rec.employee] = min(old.get(rec.employee, day), day)
        new: dict = {}
        if reposting:
            for row in self.get("employees") or []:
                if row.get("employee"):
                    day = frappe.utils.getdate(row.effective_date or self.posting_date)
                    new[row.employee] = min(new.get(row.employee, day), day)
        for employee, was in old.items():
            now = new.get(employee)
            if reposting and now == was:
                continue
            if reposting and now is not None and now > was:
                # moved forward: only documents between the old and the new date lose their data
                blocked = documents_after(employee, was, before=now)
            else:
                blocked = documents_after(employee, min(was, now) if now else was)
            if blocked:
                frappe.throw(_("Є документи, що спираються на кадрові дані"))

    def make_movements(self) -> dict[str, list[dict]]:
        """ZAR-025: one Employee History record per row on the effective date; always written.

        Hire and transfer write the row values and «works»; dismissal writes «does not work» and keeps the values
        in force on that date from the previous record.
        """
        from beeone_app.payroll.employee_history import state_on

        records = []
        for row in self.get("employees") or []:
            if not row.get("employee"):
                continue
            date = frappe.utils.getdate(row.effective_date or self.posting_date)
            if self.operation_kind == "dismissal":
                state = state_on(row.employee, date) or {}
                values = {key: state.get(key) for key in HISTORY_VALUES}
                is_working = 0
            else:
                values = {key: row.get(key) for key in HISTORY_VALUES}
                is_working = 1
            records.append(
                {
                    "employee": row.employee,
                    "period": date,
                    "is_working": is_working,
                    **values,
                    "basis_document": self.name,
                }
            )
        return {HISTORY: records}

    def _post_movements(self):
        super()._post_movements()
        self.refresh_employees()
        self.record_planned()

    def record_planned(self):
        """Planned Earnings of the order (T-2558, кадрове-переміщення.md «Рухи»): hire / transfer write «Оклад» and the
        rows of «Нарахування» from the effective date, a transfer stops the other kinds in force; a dismissal stops every
        kind in force from the next day. The records keep this document as their basis."""
        from frappe.utils import add_days

        from beeone_app.payroll.planned import planned_on

        for row in self.get("employees") or []:
            if not row.get("employee"):
                continue
            date = frappe.utils.getdate(row.get("effective_date") or self.posting_date)
            if self.operation_kind == "dismissal":
                day = add_days(date, 1)
                for kind in planned_on(row.employee, date):
                    self._write_planned(row.employee, kind["earning_kind"], day, active=False)
                continue
            wanted = {}
            if flt(row.get("salary_amount")) > 0:
                wanted[SALARY_KIND] = {"amount": flt(row.salary_amount), "percent": 0}
            for earning in self.get("earnings") or []:
                if earning.get("employee") == row.employee and earning.get("earning_kind"):
                    wanted[earning.earning_kind] = {"amount": flt(earning.amount), "percent": flt(earning.percent)}
            for kind, values in wanted.items():
                self._write_planned(row.employee, kind, date, active=True, department=row.get("department"), **values)
            if self.operation_kind == "transfer" and wanted:
                # the earnings of the order are the whole set after the transfer (ТЧ «Начисления» of 1С)
                for kind in planned_on(row.employee, date):
                    if kind["earning_kind"] not in wanted:
                        self._write_planned(row.employee, kind["earning_kind"], date, active=False)

    def _write_planned(self, employee, kind, period, active, amount=0, percent=0, department=None):
        filters = {"employee": employee, "earning_kind": kind, "period": period}
        values = {"is_active": 1 if active else 0, "amount": amount if active else 0, "percent": percent if active else 0,
                  "basis_document": self.name}
        existing = frappe.db.get_value(PLANNED, filters)
        if existing:
            frappe.db.set_value(PLANNED, existing, values)
            return
        doc = frappe.get_doc({"doctype": PLANNED, **filters, **values, "cost_department": department if active else None})
        doc.flags.ignore_permissions = True
        # the order is checked by its own posting; a stop record has no amount to check
        doc.flags.ignore_validate = not active
        doc.flags.ignore_links = True  # the basis is this document, in its own posting
        doc.insert(ignore_permissions=True)

    def _unpost_movements(self):
        super()._unpost_movements()
        self.refresh_employees()
        # a repost writes them again
        self.remove_planned()

    def remove_planned(self):
        """The Planned Earnings written by this document; for one posted before they had a basis, its «Оклад»
        records of the same date and amount."""
        for name in frappe.get_all(PLANNED, filters={"basis_document": self.name}, pluck="name"):
            frappe.delete_doc(PLANNED, name, ignore_permissions=True)
        if self.operation_kind == "dismissal":
            return
        for row in self.get("employees") or []:
            if row.get("employee") and flt(row.get("salary_amount")) > 0:
                for name in frappe.get_all(PLANNED, filters={
                        "employee": row.employee, "earning_kind": SALARY_KIND, "amount": flt(row.salary_amount),
                        "basis_document": ["is", "not set"],
                        "period": frappe.utils.getdate(row.get("effective_date") or self.posting_date)}, pluck="name"):
                    frappe.delete_doc(PLANNED, name, ignore_permissions=True)

    def refresh_employees(self):
        """Current personnel fields of the employees follow the register after posting and unposting."""
        from beeone_app.payroll.employee_history import refresh_current_fields

        for employee in dict.fromkeys(r.employee for r in self.get("employees") or [] if r.get("employee")):
            refresh_current_fields(employee)


SALARY_KIND = "salary"
PLANNED = "Planned Earnings"


def backfill_planned_salaries(organization=None):
    """Once for the employees loaded from 1С: the salaries of the posted hire / transfer orders become the planned
    «Оклад» records (the posting of an order does it from now on). Returns the number of the records made."""
    before = frappe.db.count(PLANNED)
    filters = {"docstatus": 1, "operation_kind": ["in", ["hire", "transfer"]]}
    if organization:
        filters["organization"] = organization
    for name in frappe.get_all("Hire Transfer Dismissal", filters=filters, pluck="name", order_by="posting_date, creation"):
        frappe.get_doc("Hire Transfer Dismissal", name).record_planned()
    return frappe.db.count(PLANNED) - before


@frappe.whitelist()
def make_hr_document(employee, kind):
    """ZAR-027: draft of the document for the «Прийняти», «Перевести», «Звільнити» commands of the Employee form."""
    from beeone_app.payroll.doctype.employee.employee_list import make_hr_document as make

    return make(employee, kind)


@frappe.whitelist()
def hr_to_planned_earnings(name, row_idx):
    """ZAR-027: parameters of a Planned Earnings draft for the row: employee, period, «Оклад», salary.

    Nothing is created here; the form opens a new record with these values.
    """
    doc = frappe.get_doc("Hire Transfer Dismissal", name)
    doc.check_permission("read")
    rows = doc.get("employees") or []
    idx = int(row_idx)
    row = next((r for r in rows if r.idx == idx), None)
    if row is None and 0 <= idx < len(rows):
        row = rows[idx]
    if row is None or doc.operation_kind == "dismissal" or flt(row.get("salary_amount")) <= 0:
        frappe.throw(_("Для цього рядка немає окладу"))
    return {
        "employee": row.employee,
        "period": frappe.utils.getdate(row.effective_date or doc.posting_date),
        "earning_kind": SALARY_KIND,
        "amount": flt(row.salary_amount),
    }
