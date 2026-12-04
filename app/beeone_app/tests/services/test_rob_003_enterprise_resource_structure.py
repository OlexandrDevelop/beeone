# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ROB-003: Enterprise Resource structure.

Source of truth: docs/роботи-і-послуги/ресурси-підприємства.md (sections
«Структура», «Поля», «Табличні частини», «Поведінка полів», «Права»).
Deferred (need missing objects, no stubs): the «Resource Load» register rows for
unavailability, the delete ban for resources used in the register, the future-load
warning, the predefined schedule «П'ятиденка 8 годин», the «Бачити розцінки» right.
"""

import frappe

from beeone_app.tests.base import HiveFirmTestCase


def _factory():
    try:
        from beeone_app.tests.factories.services import make_enterprise_resource
    except ImportError as exc:
        raise AssertionError(
            "make_enterprise_resource(**values) is required in "
            f"beeone_app.tests.factories.services; import failed: {exc}"
        )
    return make_enterprise_resource


class TestEnterpriseResourceStructure(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        if not frappe.db.exists("DocType", "Enterprise Resource"):
            self.fail("DocType 'Enterprise Resource' (module Services) is not implemented")

    def test_resource_fields(self):
        meta = frappe.get_meta("Enterprise Resource")

        self.assertEqual(meta.module, "Services")
        self.assertEqual(meta.title_field, "title")

        code = meta.get_field("code")
        self.assertEqual(code.fieldtype, "Data")
        self.assertEqual(code.length, 9)
        self.assertTrue(code.read_only)
        self.assertTrue(code.unique)

        title = meta.get_field("title")
        self.assertEqual(title.fieldtype, "Data")
        self.assertEqual(title.length, 100)
        self.assertTrue(title.reqd)

        for fieldname, doctype, reqd in (
            ("resource_kind", "Resource Kind", True),
            ("employee", "Employee", False),
            ("department", "Business Unit", False),
            ("work_schedule", "Work Schedule", True),
        ):
            field = meta.get_field(fieldname)
            self.assertIsNotNone(field, fieldname)
            self.assertEqual(field.fieldtype, "Link", fieldname)
            self.assertEqual(field.options, doctype, fieldname)
            self.assertEqual(bool(field.reqd), reqd, fieldname)

        capacity = meta.get_field("capacity")
        self.assertEqual(capacity.fieldtype, "Int")
        self.assertTrue(capacity.reqd)
        self.assertEqual(str(capacity.default), "1")

        cost = meta.get_field("cost_per_hour")
        self.assertIn(cost.fieldtype, ("Currency", "Float"))
        self.assertFalse(cost.reqd)

        is_active = meta.get_field("is_active")
        self.assertEqual(is_active.fieldtype, "Check")
        self.assertEqual(str(is_active.default), "1")

        self.assertEqual(meta.get_field("comment").fieldtype, "Text")
        self.assertEqual(meta.get_field("deletion_mark").fieldtype, "Check")

    def test_unavailability_table(self):
        meta = frappe.get_meta("Enterprise Resource")
        table = meta.get_field("unavailability")
        self.assertIsNotNone(table)
        self.assertEqual(table.fieldtype, "Table")

        child = frappe.get_meta(table.options)
        self.assertTrue(child.istable)
        for fieldname, fieldtype, reqd in (
            ("date_from", "Datetime", True),
            ("date_to", "Datetime", True),
            ("reason", "Data", False),
        ):
            field = child.get_field(fieldname)
            self.assertIsNotNone(field, fieldname)
            self.assertEqual(field.fieldtype, fieldtype, fieldname)
            self.assertEqual(bool(field.reqd), reqd, fieldname)
        self.assertEqual(child.get_field("reason").length, 100)

    def test_factory_make_resource(self):
        from beeone_app.tests.factories.company import make_business_unit

        make = _factory()
        unit = make_business_unit(unit_type="department")
        resource = make(title="Підйомник 1", department=unit.name, capacity=2)

        self.assertTrue(resource.name)
        self.assertTrue(frappe.db.exists("Enterprise Resource", resource.name))
        self.assertEqual(resource.title, "Підйомник 1")
        self.assertEqual(resource.department, unit.name)
        self.assertEqual(resource.capacity, 2)
        self.assertTrue(frappe.db.exists("Resource Kind", resource.resource_kind))
        self.assertTrue(frappe.db.exists("Work Schedule", resource.work_schedule))
        self.assertEqual(len(resource.code), 9)
        self.assertTrue(resource.code.isdigit())
        self.assertEqual(resource.is_active, 1)

    def test_code_autonumbering(self):
        make = _factory()
        first = make()
        second = make()
        self.assertEqual(int(second.code), int(first.code) + 1)
        copy = frappe.copy_doc(second)
        copy.title = "Копія коду"
        copy.insert(ignore_permissions=True)
        self.assertNotEqual(copy.code, second.code)
        self.assertEqual(len(copy.code), 9)

    def test_title_unique_among_not_deleted(self):
        make = _factory()
        make(title="Ресурс Унікальний")
        with self.assertRaises(frappe.ValidationError) as ctx:
            make(title="Ресурс Унікальний")
        self.assertIn("Ресурс „Ресурс Унікальний“ уже існує", str(ctx.exception))

        other = make(title="Ресурс Видалений")
        other.deletion_mark = 1
        other.save(ignore_permissions=True)
        make(title="Ресурс Видалений")

    def test_title_required(self):
        make = _factory()
        with self.assertRaises(frappe.ValidationError):
            make(title="")

    def test_kind_marked_deleted_rejected(self):
        from beeone_app.tests.factories.services import make_resource_kind

        make = _factory()
        kind = make_resource_kind(deletion_mark=1)
        with self.assertRaises(frappe.ValidationError) as ctx:
            make(resource_kind=kind.name)
        self.assertIn(f"Вид ресурсу „{kind.name}“ позначений на видалення", str(ctx.exception))

    def test_schedule_marked_deleted_rejected(self):
        from beeone_app.tests.factories.payroll import make_work_schedule

        make = _factory()
        schedule = make_work_schedule(deletion_mark=1)
        with self.assertRaises(frappe.ValidationError) as ctx:
            make(work_schedule=schedule.name)
        self.assertIn(f"Графік „{schedule.name}“ позначений на видалення", str(ctx.exception))

    def test_work_schedule_required(self):
        make = _factory()
        with self.assertRaises(frappe.ValidationError):
            make(work_schedule=None)

    def test_capacity_range(self):
        make = _factory()
        with self.assertRaises(frappe.ValidationError) as ctx:
            make(capacity=0)
        self.assertIn("Потужність має бути не менше 1", str(ctx.exception))
        with self.assertRaises(frappe.ValidationError):
            make(capacity=100)
        self.assertEqual(make(capacity=99).capacity, 99)
        self.assertEqual(make(capacity=1).capacity, 1)

    def test_cost_per_hour_not_negative(self):
        make = _factory()
        with self.assertRaises(frappe.ValidationError):
            make(cost_per_hour=-1)
        self.assertEqual(make(cost_per_hour=150.5).cost_per_hour, 150.5)
        self.assertEqual(make().cost_per_hour or 0, 0)

    def test_department_must_be_department_type(self):
        from beeone_app.tests.factories.company import make_business_unit

        make = _factory()
        warehouse = make_business_unit(unit_type="warehouse")
        with self.assertRaises(frappe.ValidationError) as ctx:
            make(department=warehouse.name)
        self.assertIn(f"Структурна одиниця „{warehouse.name}“ не є підрозділом", str(ctx.exception))

    def test_employee_kind_requires_employee(self):
        from beeone_app.tests.factories.services import make_resource_kind

        make = _factory()
        kind = make_resource_kind(resource_type="employee")
        with self.assertRaises(frappe.ValidationError) as ctx:
            make(resource_kind=kind.name)
        self.assertIn("Для ресурсу типу „Співробітник“ вкажіть співробітника", str(ctx.exception))

    def test_non_employee_kind_clears_employee(self):
        from beeone_app.tests.factories.payroll import make_employee
        from beeone_app.tests.factories.services import make_resource_kind

        make = _factory()
        kind = make_resource_kind(resource_type="equipment")
        employee = make_employee()
        resource = make(resource_kind=kind.name, employee=employee.name)
        self.assertFalse(resource.employee)

    def test_employee_resource_capacity_is_one(self):
        from beeone_app.tests.factories.payroll import make_employee
        from beeone_app.tests.factories.services import make_resource_kind

        make = _factory()
        kind = make_resource_kind(resource_type="employee")
        employee = make_employee()
        resource = make(resource_kind=kind.name, employee=employee.name, capacity=5)
        self.assertEqual(resource.employee, employee.name)
        self.assertEqual(resource.capacity, 1)

    def test_employee_assigned_to_one_resource(self):
        from beeone_app.tests.factories.payroll import make_employee
        from beeone_app.tests.factories.services import make_resource_kind

        make = _factory()
        kind = make_resource_kind(resource_type="employee")
        employee = make_employee()
        first = make(resource_kind=kind.name, employee=employee.name)
        with self.assertRaises(frappe.ValidationError) as ctx:
            make(resource_kind=kind.name, employee=employee.name)
        self.assertIn(
            f"Співробітник „{employee.name}“ уже закріплений за ресурсом „{first.name}“",
            str(ctx.exception),
        )

    def test_employee_fills_title_schedule_department(self):
        from beeone_app.tests.factories.payroll import make_employee
        from beeone_app.tests.factories.services import make_resource_kind

        make = _factory()
        kind = make_resource_kind(resource_type="employee")
        employee = make_employee()
        resource = make(resource_kind=kind.name, employee=employee.name, title=None)
        self.assertTrue(resource.title)
        self.assertTrue(resource.work_schedule)

    def test_unavailability_rows(self):
        make = _factory()
        resource = make(
            unavailability=[
                {
                    "date_from": "2026-12-01 09:00:00",
                    "date_to": "2026-12-01 18:00:00",
                    "reason": "ремонт",
                }
            ]
        )
        self.assertEqual(len(resource.unavailability), 1)
        self.assertEqual(resource.unavailability[0].reason, "ремонт")

        with self.assertRaises(frappe.ValidationError):
            make(
                unavailability=[
                    {"date_from": "2026-12-02 18:00:00", "date_to": "2026-12-02 09:00:00"}
                ]
            )
        with self.assertRaises(frappe.ValidationError):
            make(
                unavailability=[
                    {"date_from": "2026-12-02 09:00:00", "date_to": "2026-12-02 09:00:00"}
                ]
            )
        with self.assertRaises(frappe.ValidationError):
            make(unavailability=[{"date_to": "2026-12-02 09:00:00"}])

    def test_permissions(self):
        make = _factory()
        resource = make()

        for role in ("Менеджер сервісу", "Адміністратор"):
            with self.as_user([role]):
                for ptype in ("read", "create", "write"):
                    self.assertTrue(
                        frappe.has_permission("Enterprise Resource", ptype),
                        f"{role} must have {ptype}",
                    )

        for role in ("Майстер-приймальник", "Механік"):
            with self.as_user([role]):
                self.assertTrue(frappe.has_permission("Enterprise Resource", "read"), role)
                self.assertTrue(
                    frappe.has_permission("Enterprise Resource", "read", doc=resource.name), role
                )
                self.assertFalse(frappe.has_permission("Enterprise Resource", "create"), role)
                self.assertFalse(frappe.has_permission("Enterprise Resource", "write"), role)
                self.assertFalse(frappe.has_permission("Enterprise Resource", "delete"), role)

        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission("Enterprise Resource", "create"))

    def test_real_actions_by_role(self):
        make = _factory()
        resource = make()
        name = resource.name

        with self.as_user(["Менеджер сервісу"]):
            doc = frappe.get_doc("Enterprise Resource", name)
            doc.comment = "оновлено менеджером"
            doc.save()
            self.assertEqual(
                frappe.db.get_value("Enterprise Resource", name, "comment"), "оновлено менеджером"
            )

        with self.as_user(["Механік"]):
            doc = frappe.get_doc("Enterprise Resource", name)
            doc.comment = "спроба механіка"
            with self.assertRaises(frappe.PermissionError):
                doc.save()
            rows = frappe.get_list("Enterprise Resource", filters={"name": name}, fields=["name", "title"])
            self.assertEqual(len(rows), 1)
