# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Structural and contract tests for Work Schedule catalog (ZAR-015).

Acceptance criteria:
- AC1: DocType Work Schedule створений у модулі payroll як HiveFirmCatalog з ТЧ weekdays (Work Schedule Weekday) та exceptions (Work Schedule Exception).
- AC2: Поля шапки й ТЧ відповідають специфікації (code, title, schedule_type, custom_month_hours, comment, deletion_mark).
- AC3: Реалізовано фабрику make_work_schedule, права доступу та реєстрацію в DESK['Зарплата'].
- AC4: Усі тести test_zar_015_work_schedule_structure.py проходять (кожен ≤ 20 с).
- AC5: Незалежне рев'ю та повний dev/test-all.sh успішні на PostgreSQL; відкритих блокувальних зауважень немає.
"""

import csv
import importlib
from pathlib import Path

import frappe
from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories import make_tag

DOCTYPE = "Work Schedule"
WEEKDAY_DOCTYPE = "Work Schedule Weekday"
EXCEPTION_DOCTYPE = "Work Schedule Exception"


def _meta(doctype_name: str = DOCTYPE):
    return frappe.get_meta(doctype_name)


class TestZar015WorkScheduleStructure(HiveFirmTestCase):
    """Specification and contract tests for DocType Work Schedule structure (ZAR-015)."""

    def test_doctype_fields(self):
        """Header and child table fields exist with expected types, lengths, and precisions."""
        header_fields = {field.fieldname: field for field in _meta(DOCTYPE).fields}

        expected_header = {
            "code": ("Data", 9),
            "title": ("Data", 100),
            "schedule_type": ("Select", None),
            "custom_month_hours": ("Float", None),
            "comment": ("Text", None),
            "deletion_mark": ("Check", None),
            "weekdays": ("Table", None),
            "exceptions": ("Table", None),
        }
        for fieldname, (fieldtype, length) in expected_header.items():
            self.assertIn(fieldname, header_fields, f"Field '{fieldname}' missing in {DOCTYPE}")
            field = header_fields[fieldname]
            self.assertEqual(field.fieldtype, fieldtype, f"Field '{fieldname}' has wrong type")
            if length is not None:
                self.assertEqual(int(field.length), length, f"Field '{fieldname}' length mismatch")

        self.assertTrue(header_fields["code"].read_only, "code must be read_only")
        self.assertEqual(int(header_fields["custom_month_hours"].precision), 2, "custom_month_hours precision must be 2")
        self.assertEqual(header_fields["weekdays"].options, WEEKDAY_DOCTYPE)
        self.assertEqual(header_fields["exceptions"].options, EXCEPTION_DOCTYPE)

        # Child table: Work Schedule Weekday
        weekday_fields = {field.fieldname: field for field in _meta(WEEKDAY_DOCTYPE).fields}
        expected_weekday = {
            "weekday": ("Int", None),
            "hours": ("Float", None),
            "start_time": ("Time", None),
            "end_time": ("Time", None),
        }
        for fieldname, (fieldtype, length) in expected_weekday.items():
            self.assertIn(fieldname, weekday_fields, f"Field '{fieldname}' missing in {WEEKDAY_DOCTYPE}")
            field = weekday_fields[fieldname]
            self.assertEqual(field.fieldtype, fieldtype, f"Field '{fieldname}' in {WEEKDAY_DOCTYPE} has wrong type")

        self.assertEqual(int(weekday_fields["hours"].precision), 2, "weekday hours precision must be 2")

        # Child table: Work Schedule Exception
        exception_fields = {field.fieldname: field for field in _meta(EXCEPTION_DOCTYPE).fields}
        expected_exception = {
            "exception_date": ("Date", None),
            "hours": ("Float", None),
            "reason": ("Data", 100),
        }
        for fieldname, (fieldtype, length) in expected_exception.items():
            self.assertIn(fieldname, exception_fields, f"Field '{fieldname}' missing in {EXCEPTION_DOCTYPE}")
            field = exception_fields[fieldname]
            self.assertEqual(field.fieldtype, fieldtype, f"Field '{fieldname}' in {EXCEPTION_DOCTYPE} has wrong type")
            if length is not None:
                self.assertEqual(int(field.length), length, f"Field '{fieldname}' length mismatch")

        self.assertEqual(int(exception_fields["hours"].precision), 2, "exception hours precision must be 2")

    def test_required(self):
        """Header requires title, schedule_type; child tables require mandatory columns."""
        header_fields = {field.fieldname: field for field in _meta(DOCTYPE).fields}
        self.assertTrue(header_fields["title"].reqd, "title must be required")
        self.assertTrue(header_fields["schedule_type"].reqd, "schedule_type must be required")

        weekday_fields = {field.fieldname: field for field in _meta(WEEKDAY_DOCTYPE).fields}
        self.assertTrue(weekday_fields["weekday"].reqd, "weekday in weekdays must be required")
        self.assertTrue(weekday_fields["hours"].reqd, "hours in weekdays must be required")

        exception_fields = {field.fieldname: field for field in _meta(EXCEPTION_DOCTYPE).fields}
        self.assertTrue(exception_fields["exception_date"].reqd, "exception_date in exceptions must be required")
        self.assertTrue(exception_fields["hours"].reqd, "hours in exceptions must be required")

        # Negative runtime validation: inserting without title fails
        with self.assertRaises((frappe.MandatoryError, frappe.ValidationError)):
            frappe.get_doc({
                "doctype": DOCTYPE,
                "schedule_type": "five_day",
            }).insert()

    def test_schedule_type_options(self):
        """schedule_type options are five_day, six_day, shift, custom with default five_day."""
        meta = _meta(DOCTYPE)
        field = meta.get_field("schedule_type")
        self.assertIsNotNone(field, "schedule_type field not found")
        options = [opt.strip() for opt in (field.options or "").splitlines() if opt.strip()]
        for expected_opt in ("five_day", "six_day", "shift", "custom"):
            self.assertIn(expected_opt, options, f"Option '{expected_opt}' missing from schedule_type")
        self.assertEqual(field.default, "five_day", "Default schedule_type must be five_day")

    def test_time_fields_optional(self):
        """start_time and end_time in weekdays are optional."""
        weekday_fields = {field.fieldname: field for field in _meta(WEEKDAY_DOCTYPE).fields}
        self.assertFalse(bool(weekday_fields["start_time"].reqd), "start_time must not be required")
        self.assertFalse(bool(weekday_fields["end_time"].reqd), "end_time must not be required")

    def test_catalog_inheritance_and_properties(self):
        """Work Schedule inherits from HiveFirmCatalog; child tables have istable=1."""
        meta = _meta(DOCTYPE)
        self.assertEqual(meta.module, "Payroll")
        self.assertFalse(meta.istable, f"{DOCTYPE} must not be a table")
        self.assertFalse(meta.is_tree, f"{DOCTYPE} must not be a tree")
        self.assertFalse(meta.is_submittable, f"{DOCTYPE} must not be submittable")

        # Check controller class inheritance
        controller_module = importlib.import_module("hivefirm.payroll.doctype.work_schedule.work_schedule")
        controller_cls = getattr(controller_module, "WorkSchedule")
        from hivefirm.core.catalog import HiveFirmCatalog
        self.assertTrue(
            issubclass(controller_cls, HiveFirmCatalog),
            "WorkSchedule must inherit from HiveFirmCatalog",
        )

        # Check child tables are marked as istable
        self.assertTrue(_meta(WEEKDAY_DOCTYPE).istable, f"{WEEKDAY_DOCTYPE} must have istable=1")
        self.assertTrue(_meta(EXCEPTION_DOCTYPE).istable, f"{EXCEPTION_DOCTYPE} must have istable=1")

    def test_code_autoassigned(self):
        """Code is automatically assigned upon inserting a Work Schedule without code."""
        doc = frappe.get_doc({
            "doctype": DOCTYPE,
            "title": f"Графік тест {make_tag()}",
            "schedule_type": "five_day",
        })
        doc.insert()
        self.assertTrue(doc.code, "Code must be automatically assigned on insert")
        self.assertLessEqual(len(str(doc.code)), 9, "Code length must not exceed 9 characters")
        self.assertEqual(doc.name, doc.code, "Document name must equal code")

    def test_child_tables_persistence(self):
        """Work Schedule correctly saves and reloads child rows in weekdays and exceptions."""
        doc = frappe.get_doc({
            "doctype": DOCTYPE,
            "title": f"Графік ТЧ {make_tag()}",
            "schedule_type": "five_day",
            "weekdays": [
                {"weekday": 1, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
                {"weekday": 2, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
                {"weekday": 3, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
                {"weekday": 4, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
                {"weekday": 5, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
                {"weekday": 6, "hours": 0.0},
                {"weekday": 7, "hours": 0.0},
            ],
            "exceptions": [
                {"exception_date": "2026-05-01", "hours": 0.0, "reason": "День праці"},
            ],
        })
        doc.insert()

        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.weekdays), 7, "weekdays row count must be 7")
        self.assertEqual(len(reloaded.exceptions), 1, "exceptions row count must be 1")
        self.assertEqual(str(reloaded.exceptions[0].exception_date), "2026-05-01")
        self.assertEqual(float(reloaded.exceptions[0].hours), 0.0)
        self.assertEqual(reloaded.exceptions[0].reason, "День праці")

    def test_factory_make_work_schedule(self):
        """make_work_schedule returns a schedule with 7 weekday rows totaling 40 hours."""
        from hivefirm.tests.factories.payroll import make_work_schedule

        schedule = make_work_schedule()
        self.assertEqual(schedule.doctype, DOCTYPE)
        self.assertTrue(schedule.name)
        self.assertTrue(frappe.db.exists(DOCTYPE, schedule.name))
        self.assertTrue(schedule.title.startswith("Графік"), f"Title '{schedule.title}' must start with 'Графік'")
        self.assertEqual(schedule.schedule_type, "five_day")
        self.assertEqual(len(schedule.weekdays), 7, "Factory schedule must have exactly 7 weekday rows")

        total_hours = sum(float(row.hours) for row in schedule.weekdays)
        self.assertAlmostEqual(total_hours, 40.0, places=2, msg="Standard five_day schedule total hours must be 40.0")

        # Verify Mon-Fri are 8 hours and Sat-Sun are 0 hours
        weekdays_map = {row.weekday: row for row in schedule.weekdays}
        for day in range(1, 6):
            self.assertIn(day, weekdays_map)
            self.assertAlmostEqual(float(weekdays_map[day].hours), 8.0, places=2)
            self.assertTrue(str(weekdays_map[day].start_time).startswith("09:00"))
            self.assertTrue(str(weekdays_map[day].end_time).startswith("18:00"))

        for day in (6, 7):
            self.assertIn(day, weekdays_map)
            self.assertAlmostEqual(float(weekdays_map[day].hours), 0.0, places=2)

    def test_permissions_service_manager_can_create_and_write(self):
        """Role 'Менеджер сервісу' can create and write Work Schedule documents."""
        with self.as_user(["Менеджер сервісу"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"), "Service Manager must have create permission")
            self.assertTrue(frappe.has_permission(DOCTYPE, "write"), "Service Manager must have write permission")

            doc = frappe.get_doc({
                "doctype": DOCTYPE,
                "title": f"Графік сервіс {make_tag()}",
                "schedule_type": "five_day",
            })
            doc.insert()
            self.assertTrue(doc.name)

            doc.comment = "Оновлено менеджером сервісу"
            doc.save()
            self.assertEqual(doc.comment, "Оновлено менеджером сервісу")

    def test_permissions_hr_and_accountant_can_create_and_write(self):
        """Roles 'Кадровик' and 'Бухгалтер' can create and write Work Schedule documents."""
        for role in ("Кадровик", "Бухгалтер"):
            with self.subTest(role=role):
                with self.as_user([role]):
                    self.assertTrue(frappe.has_permission(DOCTYPE, "create"), f"{role} must have create permission")
                    self.assertTrue(frappe.has_permission(DOCTYPE, "write"), f"{role} must have write permission")

                    doc = frappe.get_doc({
                        "doctype": DOCTYPE,
                        "title": f"Графік {role} {make_tag()}",
                        "schedule_type": "five_day",
                    })
                    doc.insert()
                    self.assertTrue(doc.name)

                    doc.comment = f"Змінено {role}"
                    doc.save()
                    self.assertEqual(doc.comment, f"Змінено {role}")

    def test_permissions_unauthorized_user_read_only(self):
        """User without HR/Accountant/Service Manager roles can only read, not create or write."""
        # Create an existing record as Administrator
        existing = frappe.get_doc({
            "doctype": DOCTYPE,
            "title": f"Графік спільний {make_tag()}",
            "schedule_type": "five_day",
        })
        existing.insert()

        with self.as_user(["Комірник"]):
            # Positive contract: user can read
            self.assertTrue(frappe.has_permission(DOCTYPE, "read"), "Storekeeper must be able to read")
            fetched = frappe.get_doc(DOCTYPE, existing.name)
            self.assertEqual(fetched.name, existing.name)

            # Negative contract: user cannot create
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"), "Storekeeper must NOT have create permission")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": DOCTYPE,
                    "title": f"Графік комірника {make_tag()}",
                    "schedule_type": "five_day",
                }).insert()

            # Negative contract: user cannot write
            self.assertFalse(frappe.has_permission(DOCTYPE, "write"), "Storekeeper must NOT have write permission")
            fetched.comment = "Спроба зміни комірником"
            with self.assertRaises(frappe.PermissionError):
                fetched.save()

        # Guest permissions: read-only
        self.assertTrue(frappe.has_permission(DOCTYPE, "read", user="Guest"), "Guest must have read access")
        self.assertFalse(frappe.has_permission(DOCTYPE, "create", user="Guest"), "Guest must NOT have create access")
        self.assertFalse(frappe.has_permission(DOCTYPE, "write", user="Guest"), "Guest must NOT have write access")

    def test_in_desk(self):
        """DocType Work Schedule is registered in platform DESK."""
        from hivefirm.payroll.platform import DESK

        desk_items = DESK.get("Payroll") or DESK.get("Зарплата") or []
        self.assertIn(DOCTYPE, desk_items, f"{DOCTYPE} must be registered in DESK['Payroll'] or DESK['Зарплата']")

    def test_list_view_and_title_field(self):
        """Title and schedule_type appear in list view; title_field is 'title'."""
        meta = _meta(DOCTYPE)
        self.assertEqual(meta.title_field, "title")

        fields = {field.fieldname: field for field in meta.fields}
        self.assertTrue(fields["title"].in_list_view, "title must be in list view")
        self.assertTrue(fields["schedule_type"].in_list_view, "schedule_type must be in list view")

    def test_ukrainian_translations(self):
        """translations/uk.csv contains Ukrainian translations for Work Schedule and its child tables."""
        app_root = Path(__file__).resolve().parents[2]
        csv_path = app_root / "payroll" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translation file missing: {csv_path}")

        with csv_path.open(encoding="utf-8") as f:
            translations = {row[0]: row[1] for row in csv.reader(f) if len(row) >= 2}

        required_keys = [
            "Work Schedule",
            "Work Schedule Weekday",
            "Work Schedule Exception",
            "Schedule Type",
            "Custom Month Hours",
            "five_day",
            "six_day",
            "shift",
            "custom",
        ]
        for key in required_keys:
            self.assertIn(key, translations, f"Translation key '{key}' missing from uk.csv")
