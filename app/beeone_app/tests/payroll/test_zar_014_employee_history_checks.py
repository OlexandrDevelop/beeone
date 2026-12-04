"""Contract tests for ZAR-014: chronology control and state-on-date of Employee History.

Source of truth: docs/зарплата/кадрові-дані.md (sections «Контроль», «Типові запити», «Хто пише»).
Decisions where the task text and the docs leave room:
- ``state_on`` returns a dict (keys is_working, department, position, employment_type, period) or None;
  ``work_schedule`` is not asserted: the field belongs to ZAR-018 and is not in the DocType yet.
- ``employees_working_in_department`` returns a list of employee names.
- ``history`` returns a list of records ordered by period, oldest first.
- ``check_chronology`` raises frappe.ValidationError; it has no bypass parameter.
- Hire / transfer / rehire all arrive as ``is_working = 1`` and cannot be told apart by the signature
  ``(employee, period, is_working, document)``: the row kind (hire|transfer|dismissal) belongs to the
  registrar of ZAR-016. So «transfer without hire» and «transfer after dismissal» are deferred to ZAR-016
  (no stubs); here the observable rules are tested: first record is a hire, no dismissal after dismissal,
  rehire allowed, older/dismissal-before-later record rejected.
"""

import inspect

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_business_unit
from beeone_app.tests.factories.payroll import make_employee, make_employee_history, make_position

DOC = "ZAR014-DOC"


def _module():
    from beeone_app.payroll import employee_history

    return employee_history


def _record(employee, period, **values):
    values.setdefault("registrar", DOC)
    return make_employee_history(employee=employee, period=period, **values)


def _dept():
    return make_business_unit(unit_type="department").name


def _later_text(employee, date_text):
    title = frappe.db.get_value("Employee", employee, "title")
    return f"Для співробітника „{title}“ є кадровий запис пізніше за {date_text}"


class TestZar014EmployeeHistoryChecks(HiveFirmTestCase):
    # ------------------------------------------------------------ state on date
    def test_state_on_hired(self):
        e = make_employee().name
        dept, pos = _dept(), make_position().name
        _record(e, "2026-02-01", department=dept, position=pos)
        state = _module().state_on(e, "2026-03-15")
        self.assertTrue(state)
        self.assertEqual(state["is_working"], 1)
        self.assertEqual(state["department"], dept)
        self.assertEqual(state["position"], pos)
        self.assertEqual(state["employment_type"], "main")
        self.assertEqual(str(state["period"]), "2026-02-01")

    def test_state_on_before_hire_none(self):
        e = make_employee().name
        _record(e, "2026-02-01")
        self.assertIsNone(_module().state_on(e, "2026-01-31"))
        self.assertIsNone(_module().state_on(make_employee().name, "2026-03-15"))

    def test_state_on_after_dismissal(self):
        e = make_employee().name
        dept, pos = _dept(), make_position().name
        _record(e, "2026-02-01", department=dept, position=pos)
        _record(e, "2026-03-10", is_working=0, department=dept, position=pos)
        state = _module().state_on(e, "2026-03-15")
        self.assertEqual(state["is_working"], 0)
        self.assertEqual(state["department"], dept)
        self.assertEqual(state["position"], pos)
        self.assertEqual(_module().state_on(e, "2026-03-09")["is_working"], 1)

    def test_working_in_department(self):
        d1, d2 = _dept(), _dept()
        stays, moved, dismissed = make_employee().name, make_employee().name, make_employee().name
        for e in (stays, moved, dismissed):
            _record(e, "2026-02-01", department=d1)
        _record(moved, "2026-03-01", department=d2)
        _record(dismissed, "2026-03-05", is_working=0, department=d1)
        in_d1 = _module().employees_working_in_department(d1, "2026-03-15")
        in_d2 = _module().employees_working_in_department(d2, "2026-03-15")
        self.assertEqual(sorted(in_d1), [stays])
        self.assertEqual(sorted(in_d2), [moved])
        self.assertIn(moved, _module().employees_working_in_department(d1, "2026-02-15"))

    def test_history_chronological(self):
        e = make_employee().name
        _record(e, "2026-03-10")
        _record(e, "2026-01-05")
        _record(e, "2026-02-01")
        rows = _module().history(e)
        self.assertEqual([str(r["period"]) for r in rows], ["2026-01-05", "2026-02-01", "2026-03-10"])
        self.assertEqual(_module().history(make_employee().name), [])

    # ------------------------------------------------------------ chronology
    def test_first_record_must_be_hire(self):
        e = make_employee().name
        with self.assertRaises(frappe.ValidationError):
            _module().check_chronology(e, "2026-02-01", 0, DOC)
        # a hire as the first record is allowed
        _module().check_chronology(e, "2026-02-01", 1, DOC)

    def test_dismissal_without_hire_rejected(self):
        e = make_employee().name
        _record(e, "2026-03-10")
        other = make_employee().name
        with self.assertRaises(frappe.ValidationError):
            _module().check_chronology(other, "2026-03-20", 0, DOC)

    def test_record_after_dismissal_rejected(self):
        e = make_employee().name
        _record(e, "2026-02-01")
        _record(e, "2026-03-10", is_working=0)
        with self.assertRaises(frappe.ValidationError):
            _module().check_chronology(e, "2026-03-20", 0, DOC)

    def test_rehire_after_dismissal_allowed(self):
        e = make_employee().name
        _record(e, "2026-02-01")
        _record(e, "2026-03-10", is_working=0)
        _module().check_chronology(e, "2026-03-20", 1, DOC)

    def test_normal_sequence_allowed(self):
        e = make_employee().name
        _record(e, "2026-02-01")
        _module().check_chronology(e, "2026-03-01", 1, DOC)
        _module().check_chronology(e, "2026-03-01", 0, DOC)

    def test_older_record_rejected_text(self):
        e = make_employee().name
        _record(e, "2026-02-01")
        _record(e, "2026-03-10")
        with self.assertRaises(frappe.ValidationError) as ctx:
            _module().check_chronology(e, "2026-03-01", 1, DOC)
        self.assertIn(_later_text(e, "01.03.2026"), str(ctx.exception))
        self.assertIn("(", frappe.db.get_value("Employee", e, "title"))

    def test_dismissal_must_be_last(self):
        e = make_employee().name
        _record(e, "2026-02-01")
        _record(e, "2026-03-10")
        with self.assertRaises(frappe.ValidationError) as ctx:
            _module().check_chronology(e, "2026-03-01", 0, DOC)
        self.assertIn(_later_text(e, "01.03.2026"), str(ctx.exception))

    def test_no_bypass_right(self):
        e = make_employee().name
        _record(e, "2026-02-01")
        _record(e, "2026-03-10")
        params = set(inspect.signature(_module().check_chronology).parameters)
        self.assertEqual(params, {"employee", "period", "is_working", "document"})
        with self.as_user(["System Manager"]):
            with self.assertRaises(frappe.ValidationError) as ctx:
                _module().check_chronology(e, "2026-03-01", 1, DOC)
        self.assertIn(_later_text(e, "01.03.2026"), str(ctx.exception))
        previous = frappe.flags.ignore_permissions
        frappe.flags.ignore_permissions = True
        try:
            with self.assertRaises(frappe.ValidationError):
                _module().check_chronology(e, "2026-03-01", 1, DOC)
        finally:
            frappe.flags.ignore_permissions = previous
