# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Hire Transfer Dismissal document (ZAR-020): structure, numbering and rights.

Header behaviour is in hire_transfer_dismissal_form.py (ZAR-021), rows ZAR-022/023, checks ZAR-024, movements ZAR-025, cancellation ZAR-026 (dependent_documents.py).
"""

import frappe
from frappe import _

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "КП"
HISTORY = "Employee History"
HISTORY_VALUES = ("department", "position", "work_schedule", "employment_type")

HEADER_LABELS = {"operation_kind": "Вид операції", "organization": "Організація"}
ADULT_AGE = 16
MIN_AGE = 14

# ZAR-076 plugs the «accruals after the dismissal date» check in here: functions (doc, row) that throw on a violation
HR_DISMISSAL_CHECKS: list = []


def ensure_movement_registers():
    """ZAR-025: declare the register the document writes (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Hire Transfer Dismissal")
    wanted = [HISTORY] + [name for name in current if name != HISTORY]
    if current == wanted or not frappe.db.exists("Register", HISTORY):
        return
    from hivefirm.hooks import ensure_document_movements

    ensure_document_movements("Hire Transfer Dismissal", wanted)


def on_doctype_update():
    ensure_movement_registers()


class HireTransferDismissal(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_header()
        from hivefirm.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import (
            validate_condition_columns,
            validate_employee_rows,
        )

        # rows: the date defaults to the document date; employee checks (ZAR-022)
        for row in self.get("employees") or []:
            if not row.get("effective_date"):
                row.effective_date = self.posting_date
        validate_employee_rows(self)
        validate_condition_columns(self)

    def check_header(self):
        """Save: kind and organization are filled; the payroll option is on."""
        from hivefirm.company.settings import is_enabled

        for fieldname, label in HEADER_LABELS.items():
            if not self.get(fieldname):
                frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
        if not is_enabled("use_payroll"):
            frappe.throw(_("Зарплату вимкнено в налаштуваннях обліку"))

    def check_period_open(self):
        """Posting and unposting: neither the document date nor any effective date is in a closed period."""
        from hivefirm.company.policy import lock_date

        days = [self.posting_date] + [r.effective_date for r in self.get("employees") or []]
        for day in days:
            if day and lock_date(self.organization, day) is not None:
                frappe.throw(_("Дата документа в закритому періоді"))

    def check_posting(self):
        """Posting: rows exist; chronology; hire date against the start of accounting; age; dismissal extensions."""
        from hivefirm.company.settings import get_setting
        from hivefirm.payroll.employee_history import check_chronology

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
        super()._check_before_unpost()

    def check_dependent_documents(self, reposting=False):
        """ZAR-026: the records written by this document cannot go (cancel) or move back (repost) under posted documents."""
        from hivefirm.payroll.dependent_documents import documents_after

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
        from hivefirm.payroll.employee_history import state_on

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

    def _unpost_movements(self):
        super()._unpost_movements()
        self.refresh_employees()

    def refresh_employees(self):
        """Current personnel fields of the employees follow the register after posting and unposting."""
        from hivefirm.payroll.employee_history import refresh_current_fields

        for employee in dict.fromkeys(r.employee for r in self.get("employees") or [] if r.get("employee")):
            refresh_current_fields(employee)
