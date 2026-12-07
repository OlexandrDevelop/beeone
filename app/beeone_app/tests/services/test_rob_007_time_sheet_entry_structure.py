# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Contract tests for the Time Sheet Entry document structure (ROB-007).

Source of truth: docs/роботи-і-послуги/облік-робочого-часу.md
Sections: Призначення; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа;
          Перевірки при записі і проведенні; Права.
The task file differs from the docs (table 'rows' instead of 'entries', employee Link User,
posting_date only, period_month, prefix ОРЧ, no work_date/total_hours/customer_order/is_billable);
the docs win, see the handoff.
"""

import csv
from beeone_app.tests.base import desk_names
from pathlib import Path

import frappe

from beeone_app.tests.base import BeeOneTestCase


def _factory():
    from beeone_app.tests.factories.services import make_time_sheet_entry
    return make_time_sheet_entry


class TestTimeSheetEntryStructure(BeeOneTestCase):
    def test_time_sheet_submittable(self):
        """Time Sheet Entry існує, проводиться, модуль Services, клас контролера."""
        self.assertTrue(frappe.db.exists("DocType", "Time Sheet Entry"), "DocType 'Time Sheet Entry' must exist")
        meta = frappe.get_meta("Time Sheet Entry")
        self.assertEqual(meta.module, "Services")
        self.assertEqual(meta.is_submittable, 1)
        from beeone_app.services.doctype.time_sheet_entry.time_sheet_entry import TimeSheetEntry
        self.assertEqual(TimeSheetEntry.__name__, "TimeSheetEntry")

    def test_header_fields(self):
        """Поля шапки за docs: типи, обов'язковість, лише читання."""
        meta = frappe.get_meta("Time Sheet Entry")
        expected = {
            "posting_date": ("Date", None),
            "posting_time": ("Time", None),
            "organization": ("Link", "Organization"),
            "employee": ("Link", "Employee"),
            "department": ("Link", "Business Unit"),
            "responsible": ("Link", "User"),
            "total_hours": ("Float", None),
            "comment": ("Text", None),
        }
        for name, (ftype, options) in expected.items():
            field = meta.get_field(name)
            self.assertIsNotNone(field, f"Field '{name}' must exist")
            self.assertIn(field.fieldtype, (ftype, "Small Text", "Long Text") if name == "comment" else (ftype,), name)
            if options:
                self.assertEqual(field.options, options, name)
        for name in ("posting_date", "organization", "employee", "department"):
            self.assertTrue(meta.get_field(name).reqd, f"'{name}' must be mandatory")
        self.assertFalse(meta.get_field("responsible").reqd)
        self.assertTrue(meta.get_field("total_hours").read_only, "total_hours is calculated")
        self.assertEqual(str(meta.get_field("total_hours").precision), "2")

    def test_rows_table(self):
        """ТЧ «Час» (entries): дата роботи, вид робіт, замовлення, години, оплачується, опис."""
        meta = frappe.get_meta("Time Sheet Entry")
        entries = meta.get_field("entries")
        self.assertIsNotNone(entries, "Table 'entries' must exist")
        self.assertEqual(entries.fieldtype, "Table")
        self.assertEqual(entries.options, "Time Sheet Entry Row")
        row = frappe.get_meta("Time Sheet Entry Row")
        self.assertTrue(row.istable)
        for name, ftype, options in (
            ("work_date", "Date", None),
            ("work_kind", "Link", "Work Kind"),
            ("customer_order", "Link", None),
            ("hours", "Float", None),
            ("is_billable", "Check", None),
            ("description", "Small Text", None),
        ):
            field = row.get_field(name)
            self.assertIsNotNone(field, f"Row field '{name}' must exist")
            self.assertEqual(field.fieldtype, ftype, name)
            if options:
                self.assertEqual(field.options, options, name)
        for name in ("work_date", "work_kind", "hours"):
            self.assertTrue(row.get_field(name).reqd, f"Row '{name}' must be mandatory")
        self.assertFalse(row.get_field("customer_order").reqd)
        self.assertEqual(str(row.get_field("hours").precision), "2")
        self.assertLessEqual(int(row.get_field("description").length or 1024), 1024)

    def test_factory_make_sheet(self):
        """Фабрика створює збережений табель; total_hours рахує сервер."""
        doc = _factory()()
        self.assertEqual(doc.doctype, "Time Sheet Entry")
        self.assertTrue(doc.name)
        self.assertTrue(frappe.db.exists("Time Sheet Entry", doc.name))
        self.assertEqual(len(doc.entries), 1)
        self.assertEqual(doc.entries[0].hours, 2)
        self.assertEqual(doc.total_hours, 2)

    def test_numbering_prefix(self):
        """Нумерація як у 1С (T-2739): номер без року, ідентифікатор — номер і дві цифри року."""
        doc = _factory()()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(doc.name.endswith(f"-{frappe.utils.getdate(doc.posting_date):%y}"), doc.name)

    def test_total_hours_server_calculated(self):
        """total_hours = Σ hours; значення з форми ігнорується, перерахунок при зміні рядків."""
        base = _factory()()
        kind = base.entries[0].work_kind
        today = frappe.utils.today()
        doc = _factory()(
            organization=base.organization, department=base.department, employee=base.employee,
            total_hours=999,
            entries=[
                {"work_date": today, "work_kind": kind, "hours": 1.5},
                {"work_date": today, "work_kind": kind, "hours": 2.25},
            ],
        )
        self.assertEqual(doc.total_hours, 3.75)
        doc.entries[1].hours = 4
        doc.save(ignore_permissions=True)
        self.assertEqual(doc.total_hours, 5.5)
        doc.remove(doc.entries[0])
        doc.save(ignore_permissions=True)
        self.assertEqual(doc.total_hours, 4)

    def test_hours_range(self):
        """hours > 0 і ≤ 24 — повідомлення з docs."""
        base = _factory()()
        for bad in (0, -1, 24.5):
            base.entries[0].hours = bad
            with self.assertRaises(frappe.ValidationError) as ctx:
                base.save(ignore_permissions=True)
            self.assertIn("Години в рядку 1 мають бути більшими за нуль і не більшими за 24", str(ctx.exception))
        base.entries[0].hours = 24
        base.save(ignore_permissions=True)
        self.assertEqual(base.total_hours, 24)

    def test_work_kind_must_be_item(self):
        """Вид робіт — елемент, а не група."""
        from beeone_app.tests.factories.services import make_work_kind
        group = make_work_kind(is_group=1)
        base = _factory()()
        base.entries[0].work_kind = group.name
        with self.assertRaises(frappe.ValidationError) as ctx:
            base.save(ignore_permissions=True)
        self.assertIn("(рядок 1) — група", str(ctx.exception))

    def test_department_must_be_department_type(self):
        """Підрозділ — структурна одиниця типу «Підрозділ»."""
        from beeone_app.tests.factories.company import make_business_unit
        warehouse = make_business_unit(unit_type="warehouse")
        with self.assertRaises(frappe.ValidationError) as ctx:
            _factory()(department=warehouse.name)
        self.assertIn("не є підрозділом", str(ctx.exception))

    def test_submit_requires_rows(self):
        """Проведення без рядків заборонене."""
        doc = _factory()(entries=[])
        with self.assertRaises(frappe.ValidationError) as ctx:
            doc.submit()
        self.assertIn("Не заповнено список „Час“", str(ctx.exception))

    def test_time_tracking_must_be_enabled(self):
        """Запис при вимкненому use_time_tracking заборонений."""
        from beeone_app.tests.factories.company import make_beeone_settings
        doc = _factory()()
        make_beeone_settings(use_time_tracking=0)
        try:
            with self.assertRaises(frappe.ValidationError) as ctx:
                doc.save(ignore_permissions=True)
            self.assertIn("Облік робочого часу вимкнено в налаштуваннях обліку", str(ctx.exception))
        finally:
            make_beeone_settings(use_time_tracking=1)

    def test_permissions(self):
        """Права: створюють Співробітник і Менеджер сервісу; роль без прав не бачить документ."""
        doc = _factory()()
        for role in ("Адміністратор", "Менеджер сервісу", "Співробітник"):
            with self.as_user([role]):
                self.assertTrue(frappe.has_permission("Time Sheet Entry", "create"), role)
        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission("Time Sheet Entry", "create"))
            self.assertFalse(frappe.has_permission("Time Sheet Entry", "read"))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_list("Time Sheet Entry", limit=1)
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc("Time Sheet Entry", doc.name).check_permission("read")

    def test_translations_and_desk(self):
        """Переклади нових рядків в uk.csv і реєстрація: POSTED_EDITABLE, DESK['Роботи']."""
        from beeone_app.services import platform
        self.assertIn("Time Sheet Entry", desk_names(platform.DESK["services"]))
        self.assertIn("Time Sheet Entry", getattr(platform, "POSTED_EDITABLE", []))
        path = Path(frappe.get_app_path("beeone_app", "services", "translations", "uk.csv"))
        with path.open(encoding="utf-8", newline="") as handle:
            sources = {row[0] for row in csv.reader(handle) if row}
        for source in ("Time Sheet Entry", "Time Sheet Entry Row"):
            self.assertIn(source, sources, f"uk.csv must translate '{source}'")
