"""Behavior of the Position catalog fields (ZAR-007), docs/зарплата/посади.md."""

import frappe

from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.payroll import make_employee, make_employee_history, make_position

TITLE = "Менеджер з продажу"
KP_ERROR = "Код за КП має складатися з цифр"


def _insert(**values):
    data = {"doctype": "Position", "title": TITLE}
    data.update(values)
    return frappe.get_doc(data).insert(ignore_permissions=True)


def _mark(position):
    """Set the deletion mark and save; return the messages shown to the user by this save."""
    frappe.local.message_log = []
    position.deletion_mark = 1
    position.save(ignore_permissions=True)
    return list(frappe.local.message_log)


class TestPositionBehavior(HiveFirmTestCase):
    def test_code_assigned_on_first_save(self):
        doc = frappe.get_doc({"doctype": "Position", "title": TITLE})
        self.assertFalse(doc.code)
        doc.insert(ignore_permissions=True)
        self.assertTrue(doc.code)
        self.assertLessEqual(len(doc.code), 9)
        other = _insert(title=TITLE + " 2")
        self.assertNotEqual(doc.code, other.code)

    def test_code_new_on_copy(self):
        original = _insert()
        duplicate = form_helpers.copy(original)
        self.assertFalse(duplicate.code)
        duplicate.insert(ignore_permissions=True)
        self.assertTrue(duplicate.code)
        self.assertNotEqual(duplicate.code, original.code)

    def test_title_required(self):
        doc = frappe.get_doc({"doctype": "Position"})
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)

    def test_title_unique(self):
        _insert()
        with self.assertRaises(frappe.ValidationError) as ctx:
            _insert()
        self.assertIn(f"Посада „{TITLE}“ уже існує", str(ctx.exception))

    def test_title_unique_ignores_marked(self):
        first = _insert()
        first.deletion_mark = 1
        first.save(ignore_permissions=True)
        duplicate = _insert()
        self.assertTrue(frappe.db.exists("Position", duplicate.name))
        self.assertNotEqual(first.name, duplicate.name)

    def test_title_unique_on_rename_to_existing(self):
        _insert()
        other = _insert(title=TITLE + " 2")
        other.title = TITLE
        with self.assertRaises(frappe.ValidationError) as ctx:
            other.save(ignore_permissions=True)
        self.assertIn(f"Посада „{TITLE}“ уже існує", str(ctx.exception))

    def test_title_unique_not_against_self(self):
        doc = _insert()
        doc.comment = "оновлено"
        doc.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("Position", doc.name, "comment"), "оновлено")

    def test_copy_title_suffix(self):
        original = _insert()
        self.assertEqual(form_helpers.copy(original).title, f"{TITLE} (копія)")

    def test_kp_code_valid(self):
        for index, value in enumerate(("1234", "1234.1")):
            doc = _insert(title=f"{TITLE} {index}", kp_code=value)
            self.assertEqual(frappe.db.get_value("Position", doc.name, "kp_code"), value)

    def test_kp_code_invalid(self):
        for index, value in enumerate(("12A4", "123", "1234.12")):
            with self.assertRaises(frappe.ValidationError) as ctx:
                _insert(title=f"{TITLE} {index}", kp_code=value)
            self.assertIn(KP_ERROR, str(ctx.exception))

    def test_kp_code_invalid_on_update(self):
        doc = _insert(kp_code="1234")
        doc.kp_code = "12A4"
        with self.assertRaises(frappe.ValidationError) as ctx:
            doc.save(ignore_permissions=True)
        self.assertIn(KP_ERROR, str(ctx.exception))

    def test_kp_code_empty_ok(self):
        doc = _insert()
        self.assertFalse(frappe.db.get_value("Position", doc.name, "kp_code"))

    def test_deletion_mark_warns_if_occupied(self):
        position = make_position()
        make_employee_history(position=position.name)
        messages = _mark(position)
        self.assertEqual(frappe.db.get_value("Position", position.name, "deletion_mark"), 1)
        self.assertTrue(messages, "a warning is expected for an occupied position")

    def test_deletion_mark_silent_if_free(self):
        position = make_position()
        messages = _mark(position)
        self.assertEqual(frappe.db.get_value("Position", position.name, "deletion_mark"), 1)
        self.assertFalse(messages)

    def test_deletion_mark_silent_if_employee_moved_away(self):
        position = make_position()
        other = make_position()
        employee = make_employee()
        make_employee_history(employee=employee.name, period="2026-01-01", position=position.name)
        make_employee_history(employee=employee.name, period="2026-03-01", position=other.name)
        self.assertFalse(_mark(position), "the latest data put the employee on another position")

    def test_deletion_mark_silent_if_employee_dismissed(self):
        position = make_position()
        employee = make_employee()
        make_employee_history(employee=employee.name, period="2026-01-01", position=position.name)
        make_employee_history(
            employee=employee.name, period="2026-03-01", is_working=0, position=position.name
        )
        self.assertFalse(_mark(position), "the latest data say the employee no longer works")

    def test_deletion_mark_keeps_history_untouched(self):
        position = make_position()
        history = make_employee_history(position=position.name)
        _mark(position)
        self.assertEqual(frappe.db.get_value("Employee History", history.name, "position"), position.name)

    def test_title_genitive_not_changed_on_title_change(self):
        doc = _insert(title_genitive="менеджера з продажу")
        changed = form_helpers.change(doc, "title", "Керівник відділу")
        self.assertEqual(changed.title_genitive, "менеджера з продажу")
        changed.save(ignore_permissions=True)
        self.assertEqual(
            frappe.db.get_value("Position", doc.name, "title_genitive"), "менеджера з продажу"
        )
