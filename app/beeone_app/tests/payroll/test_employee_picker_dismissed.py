"""Dismissed employees in every Employee picker (owner 2026-12-09).

Working employees first, dismissed ones after them with «звільнено з ДД.ММ.РРРР» and the `inactive` flag the
client greys; they stay selectable; an employee hired again after a dismissal is working. The platform hook
`link_search_inactive` (frappe.desk.search) serves the default search, custom queries and the selection window.
Source: docs/зарплата/співробітники.md («Випадаючий список вибору»), docs/05-платформа.md.
"""
from unittest.mock import patch

import frappe

from beeone_app.payroll.employee_history import dismissed_notes, refresh_current_fields
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.payroll import make_employee, make_employee_history, make_individual, make_tax_id

PAYSLIP_QUERY = "beeone_app.payroll.report.payslip.payslip.employee_query"


class TestEmployeePickerDismissed(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.organization = make_organization().name

    def employee(self, last_name, *history):
        """An employee of the test organization with history records (period, is_working), oldest first."""
        person = make_individual(last_name=last_name, tax_id=make_tax_id())
        employee = make_employee(organization=self.organization, individual=person.name)
        for period, is_working in history:
            make_employee_history(employee=employee.name, period=period, is_working=is_working)
        refresh_current_fields(employee.name)
        return employee.name

    def search(self, txt="", **kwargs):
        from frappe.desk.search import search_link

        kwargs.setdefault("filters", {"organization": self.organization})
        kwargs.setdefault("page_length", 50)
        return search_link("Employee", txt, **kwargs)

    def test_dismissed_after_working_greyed_with_note(self):
        # alphabetically the dismissed one comes first: the order must still put the working one before it
        gone = self.employee("Абрамов", ("2025-01-10", 1), ("2026-03-15", 0))
        works = self.employee("Яковенко", ("2026-01-05", 1))
        rows = self.search()
        self.assertEqual([r["value"] for r in rows], [works, gone])
        working, dismissed = rows
        self.assertFalse(working.get("inactive"))
        self.assertNotIn("inactive_note", working)
        self.assertEqual(dismissed["inactive"], 1)
        self.assertIn("15.03.2026", dismissed["inactive_note"])
        lang = frappe.local.lang
        frappe.local.lang = "uk"
        try:
            self.assertEqual(dismissed_notes([gone])[gone], "звільнено з 15.03.2026")
        finally:
            frappe.local.lang = lang

    def test_rehired_employee_is_working(self):
        back = self.employee("Бондар", ("2024-02-01", 1), ("2025-06-30", 0), ("2026-02-01", 1))
        rows = self.search()
        self.assertEqual([r["value"] for r in rows], [back])
        self.assertFalse(rows[0].get("inactive"))
        self.assertEqual(dismissed_notes([back]), {})

    def test_working_employees_fill_the_first_page(self):
        """The default search fetches the working ones first, so many dismissed ones do not push them off the page."""
        gone = [self.employee("Аааа" + "абв"[i], ("2025-01-10", 1), ("2026-02-1" + str(i), 0)) for i in range(3)]
        works = self.employee("Яяяя", ("2026-01-05", 1))
        rows = self.search(page_length=2)
        self.assertEqual(rows[0]["value"], works)
        self.assertFalse(rows[0].get("inactive"))
        self.assertIn(rows[1]["value"], gone)
        self.assertEqual(rows[1]["inactive"], 1)

    def test_dismissed_found_by_text_and_selectable(self):
        gone = self.employee("Звільнюваний", ("2025-01-10", 1), ("2026-03-15", 0))
        rows = self.search("Звільнюван")
        self.assertEqual([r["value"] for r in rows], [gone])
        self.assertEqual(rows[0]["inactive"], 1)
        # the link check (saving a history document) still accepts the dismissed one
        from frappe.desk.search import search_widget

        found = search_widget("Employee", gone, filters={}, for_link_validation=True, page_length=1)
        self.assertEqual([r[0] for r in found], [gone])

    def test_custom_query_of_a_form_is_marked_and_reordered(self):
        """A field's own query (the payslip report filter) keeps its selection; the dismissed go after the working."""
        gone = self.employee("Абрамов", ("2025-01-10", 1), ("2026-03-15", 0))
        works = self.employee("Яковенко", ("2026-01-05", 1))
        payslip = "beeone_app.payroll.report.payslip.payslip"
        with patch(f"{payslip}.is_self_service", return_value=False), patch(
            f"{payslip}.employees_with_records", return_value=[gone, works]
        ):
            rows = self.search(query=PAYSLIP_QUERY, filters={"organization": self.organization})
        self.assertEqual([r["value"] for r in rows], [works, gone])
        self.assertEqual(rows[1]["inactive"], 1)
        self.assertIn("15.03.2026", rows[1]["inactive_note"])

    def test_selection_window_rows_are_marked(self):
        """search_widget(as_dict) — the «…» selection window — marks the rows too."""
        from frappe.desk.search import search_widget

        gone = self.employee("Абрамов", ("2025-01-10", 1), ("2026-03-15", 0))
        works = self.employee("Яковенко", ("2026-01-05", 1))
        rows = search_widget(
            "Employee", "", filters={"organization": self.organization}, page_length=20, as_dict=True
        )
        self.assertEqual([r["name"] for r in rows], [works, gone])
        self.assertEqual(rows[1]["inactive"], 1)
        self.assertFalse(rows[0].get("inactive"))
