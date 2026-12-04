# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for the Piecework Order document structure (ROB-008).

Source of truth: docs/роботи-і-послуги/відрядний-наряд.md
Sections: Призначення; Нумерація і дата; Поля шапки; Табличні частини; Підсумки документа;
          Перевірки при записі і проведенні; Статуси; Права.
The task file differs from the docs (employee Link User, work_kind, Currency, ВН-.YYYY.-.#####);
the docs win, see the handoff.
"""

import csv
from beeone_app.tests.base import desk_names
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase


def _factory():
    from beeone_app.tests.factories.services import make_piecework_order
    return make_piecework_order


class TestPieceworkOrderStructure(HiveFirmTestCase):
    def test_piecework_submittable(self):
        """Піддокумент: Piecework Order існує, проводиться, модуль Services."""
        self.assertTrue(frappe.db.exists("DocType", "Piecework Order"), "DocType 'Piecework Order' must exist")
        meta = frappe.get_meta("Piecework Order")
        self.assertEqual(meta.module, "Services")
        self.assertEqual(meta.is_submittable, 1)
        from beeone_app.services.doctype.piecework_order.piecework_order import PieceworkOrder
        self.assertEqual(PieceworkOrder.__name__, "PieceworkOrder")

    def test_header_fields(self):
        """Поля шапки за docs: типи, обов'язковість, лише читання."""
        meta = frappe.get_meta("Piecework Order")
        expected = {
            "posting_date": ("Date", None),
            "posting_time": ("Time", None),
            "organization": ("Link", "Organization"),
            "department": ("Link", "Business Unit"),
            "state": ("Select", None),
            "responsible": ("Link", "Employee"),
            "total_amount": ("Currency", None),
            "comment": ("Text", None),
        }
        for name, (ftype, options) in expected.items():
            field = meta.get_field(name)
            self.assertIsNotNone(field, f"Field '{name}' must exist")
            self.assertIn(field.fieldtype, (ftype, "Small Text", "Long Text") if name == "comment" else (ftype,))
            if options:
                self.assertEqual(field.options, options, name)
        self.assertIsNotNone(meta.get_field("order"), "Field 'order' (composite source) must exist")
        for name in ("posting_date", "organization", "department"):
            self.assertTrue(meta.get_field(name).reqd, f"'{name}' must be mandatory")
        self.assertTrue(meta.get_field("total_amount").read_only, "total_amount is calculated")
        self.assertTrue(meta.get_field("state").read_only, "state is changed only by the payroll accrual")
        state_options = [o for o in (meta.get_field("state").options or "").split("\n") if o]
        self.assertTrue(state_options, "state must have options from the piecework_state enum")

    def test_works_table(self):
        """ТЧ «Роботи»: співробітник, номенклатура, кількість, одиниця, розцінка, сума."""
        meta = frappe.get_meta("Piecework Order")
        works = meta.get_field("works")
        self.assertIsNotNone(works, "Table 'works' must exist")
        self.assertEqual(works.fieldtype, "Table")
        self.assertEqual(works.options, "Piecework Order Row")
        row = frappe.get_meta("Piecework Order Row")
        self.assertTrue(row.istable)
        for name, ftype, options in (
            ("employee", "Link", "Employee"),
            ("item", "Link", "Item"),
            ("qty", "Float", None),
            ("uom", "Link", None),
            ("conversion_factor", "Float", None),
            ("rate", "Currency", None),
            ("amount", "Currency", None),
        ):
            field = row.get_field(name)
            self.assertIsNotNone(field, f"Row field '{name}' must exist")
            self.assertEqual(field.fieldtype, ftype, name)
            if options:
                self.assertEqual(field.options, options, name)
        for name in ("employee", "item", "qty", "rate"):
            self.assertTrue(row.get_field(name).reqd, f"Row '{name}' must be mandatory")
        self.assertTrue(row.get_field("amount").read_only, "amount is calculated")

    def test_factory_make_order(self):
        """Фабрика створює відрядний наряд; суми рахує сервер."""
        doc = _factory()()
        self.assertEqual(doc.doctype, "Piecework Order")
        self.assertTrue(doc.name)
        self.assertEqual(doc.state, "done")
        self.assertEqual(len(doc.works), 1)
        self.assertEqual(doc.works[0].amount, 20)
        self.assertEqual(doc.total_amount, 20)

    def test_amounts_are_server_calculated(self):
        """amount = round(qty × rate, 2); total_amount = Σ amount; значення з форми ігнорується."""
        base = _factory()()
        row = base.works[0]
        doc = _factory()(works=[
            {"employee": row.employee, "item": row.item, "uom": row.uom, "conversion_factor": 1,
             "qty": 1.333, "rate": 7.77, "amount": 999},
            {"employee": row.employee, "item": row.item, "uom": row.uom, "conversion_factor": 1,
             "qty": 3, "rate": 0.5},
        ], organization=base.organization, department=base.department)
        self.assertEqual(doc.works[0].amount, round(1.333 * 7.77, 2))
        self.assertEqual(doc.works[1].amount, 1.5)
        self.assertEqual(doc.total_amount, round(doc.works[0].amount + 1.5, 2))
        doc.works[1].qty = 4
        doc.save(ignore_permissions=True)
        self.assertEqual(doc.works[1].amount, 2)
        self.assertEqual(doc.total_amount, round(doc.works[0].amount + 2, 2))

    def test_row_validations(self):
        """qty > 0, rate ≥ 0 — повідомлення з docs."""
        base = _factory()()
        row = base.works[0]
        row.qty = 0
        with self.assertRaises(frappe.ValidationError) as ctx:
            base.save(ignore_permissions=True)
        self.assertIn("Кількість у рядку 1 має бути більшою за нуль", str(ctx.exception))
        row.qty = 1
        row.rate = -1
        with self.assertRaises(frappe.ValidationError):
            base.save(ignore_permissions=True)

    def test_uom_must_belong_to_item(self):
        """Одиниця — лише з одиниць номенклатури."""
        from beeone_app.tests.factories.products import make_uom
        base = _factory()()
        base.works[0].uom = make_uom().name
        with self.assertRaises(frappe.ValidationError) as ctx:
            base.save(ignore_permissions=True)
        self.assertIn("не належить номенклатурі", str(ctx.exception))

    def test_state_not_manual(self):
        """Стан змінюється лише нарахуванням зарплати."""
        doc = _factory()()
        doc.state = "paid"
        with self.assertRaises(frappe.ValidationError) as ctx:
            doc.save(ignore_permissions=True)
        self.assertIn("Стан відрядного наряду змінюється лише нарахуванням зарплати", str(ctx.exception))

    def test_submit_requires_rows(self):
        """Проведення без рядків заборонене."""
        doc = _factory()(works=[])
        with self.assertRaises(frappe.ValidationError) as ctx:
            doc.submit()
        self.assertIn("Не заповнено список „Роботи“", str(ctx.exception))

    def test_department_must_be_department_type(self):
        """Підрозділ — структурна одиниця типу «Підрозділ»."""
        from beeone_app.tests.factories.company import make_business_unit
        warehouse = make_business_unit(unit_type="warehouse")
        with self.assertRaises(frappe.ValidationError) as ctx:
            _factory()(department=warehouse.name)
        self.assertIn("не є підрозділом", str(ctx.exception))

    def test_translations_and_desk(self):
        """Переклади нових рядків в uk.csv і реєстрація на робочому столі."""
        from beeone_app.services.platform import DESK
        self.assertIn("Piecework Order", desk_names(DESK["services"]))
        path = Path(frappe.get_app_path("beeone_app", "services", "translations", "uk.csv"))
        with path.open(encoding="utf-8", newline="") as handle:
            sources = {row[0] for row in csv.reader(handle) if row}
        for source in ("Piecework Order", "Piecework Order Row"):
            self.assertIn(source, sources, f"uk.csv must translate '{source}'")
