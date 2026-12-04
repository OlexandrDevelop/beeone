# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2262: posting of Production Order, Material Allocation, Piecework Order and Budget.

Source of truth: docs/виробництво/замовлення-на-виробництво.md, docs/виробництво/розподіл-запасів.md,
docs/роботи-і-послуги/відрядний-наряд.md, docs/бюджетування/бюджет.md («Рухи по регістрах»).

Contract fixed by the tests:
- every document is declared a writer of its registers in Document Movements by an `ensure_movement_registers`
  connected in `core/registration.py` (Production Order: Production Orders Register, Stock; Material Allocation:
  Work In Progress; Piecework Order: Worked Time Register; Budget: Budget Register);
- Production Order: a receipt of the quantity per product row; «closed» adds an expense of the balance not yet produced,
  «canceled» writes nothing; the reserve of materials is an expense of the free balance plus a receipt into the reserve
  (`production_order` = the order) at the average cost, and cannot exceed the free balance;
- Material Allocation: per cost × product an expense (empty product) and a receipt (the product) of the share, the
  kopeck rest on the last product; amount ≤ balance, Σ share = 100;
- Piecework Order: a receipt per work row (record kind piecework, hours 0), unposting refused when paid;
- Budget: one receipt per line with the direction of the item, `plan_period` aligned to the scenario, state
  approved/draft, a second posted budget on the same dimensions refused;
- cancelling removes the rows.
"""

import frappe

from beeone_app.tests.base import HiveFirmTestCase


def _rows(register, doc, order="line_no, name"):
    return frappe.get_all(
        register, filters={"registrar_type": doc.doctype, "registrar": doc.name}, fields=["*"], order_by=order
    )


class TestT2262ProductionDocumentsMovements(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)

    # ------------------------------------------------------------ declarations

    def test_registers_declared(self):
        from beeone_app.core.registration import DOCUMENTS, ensure_all

        ensure_all()
        for document_type, registers in (
            ("Production Order", ["Production Orders Register", "Stock"]),
            ("Material Allocation", ["Work In Progress"]),
            ("Piecework Order", ["Worked Time Register"]),
            ("Budget", ["Budget Register"]),
        ):
            declared = [r.register for r in frappe.get_doc("Document Movements", document_type).registers]
            for register in registers:
                self.assertIn(register, declared, document_type)
        for path in (
            "beeone_app.manufacturing.doctype.production_order.production_order_movements.ensure_movement_registers",
            "beeone_app.manufacturing.doctype.material_allocation.material_allocation_movements.ensure_movement_registers",
            "beeone_app.services.doctype.piecework_order.piecework_order.ensure_movement_registers",
            "beeone_app.budgeting.doctype.budget.budget_movements.ensure_movement_registers",
        ):
            self.assertIn(path, DOCUMENTS)

    # ------------------------------------------------------------ Production Order

    def _put_stock(self, order, item, qty, amount):
        from beeone_app.tests.factories.inventory import put_record

        put_record(
            "Stock",
            "receipt",
            organization=order.organization,
            warehouse=order.warehouse_materials,
            item=item.name,
            qty=qty,
            amount=amount,
        )

    def _order(self, **values):
        from beeone_app.tests.factories.manufacturing import make_production_order
        from beeone_app.tests.factories.products import make_item

        self.material = make_item()
        order = make_production_order(
            materials=[
                {
                    "product_row": 1,
                    "item": self.material.name,
                    "qty": 5,
                    "uom_doctype": "UOM",
                    "uom": self.material.stock_uom,
                    "conversion_factor": 1,
                    "reserve": 4,
                }
            ],
            reserve_materials=1,
            **values,
        )
        return order

    def test_order_writes_orders_register_and_reserve(self):
        order = self._order()
        self._put_stock(order, self.material, 10, 200)
        order.submit()
        orders = _rows("Production Orders Register", order)
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0].production_order, order.name)
        self.assertEqual(orders[0].qty, 1)
        stock = _rows("Stock", order)
        self.assertEqual(len(stock), 2)
        free = [r for r in stock if not r.production_order][0]
        reserve = [r for r in stock if r.production_order == order.name][0]
        self.assertEqual((free.qty, free.amount), (-4, -80))
        self.assertEqual((reserve.qty, reserve.amount), (4, 80))
        self.assertEqual(reserve.warehouse, order.warehouse_materials)

    def test_reserve_not_written_without_the_flag_or_when_closed(self):
        order = self._order()
        order.db_set("reserve_materials", 0)
        self._put_stock(order, self.material, 10, 200)
        order.reload().submit()
        self.assertEqual(_rows("Stock", order), [])
        order.reload()
        order.reserve_materials = 1
        order.save()
        self.assertEqual(len(_rows("Stock", order)), 2)
        order.state = "closed"
        order.save()
        self.assertEqual(_rows("Stock", order), [])

    def test_reserve_cannot_exceed_free_balance(self):
        order = self._order()
        self._put_stock(order, self.material, 2, 40)
        with self.assertRaises(frappe.ValidationError):
            order.submit()
        self.assertEqual(_rows("Stock", order), [])

    def test_closed_order_closes_the_balance(self):
        order = self._order()
        self._put_stock(order, self.material, 10, 200)
        order.submit()
        order.reload()
        order.state = "closed"
        order.save()
        rows = _rows("Production Orders Register", order)
        self.assertEqual(sorted((r.direction, r.qty) for r in rows), [("expense", -1), ("receipt", 1)])

    def test_canceled_state_writes_nothing(self):
        order = self._order()
        self._put_stock(order, self.material, 10, 200)
        order.submit()
        order.reload()
        order.state = "canceled"
        order.save()
        self.assertEqual(_rows("Production Orders Register", order), [])
        self.assertEqual(_rows("Stock", order), [])

    def test_unpost_removes_rows_and_is_refused_with_allocation(self):
        order = self._order()
        self._put_stock(order, self.material, 10, 200)
        order.submit()
        allocation = self._allocation(order, submit=True)
        with self.assertRaises(frappe.ValidationError) as ctx:
            order.reload().cancel()
        self.assertIn("Скасуйте спочатку документи", str(ctx.exception))
        allocation.cancel()
        order.reload().cancel()
        self.assertEqual(_rows("Production Orders Register", order), [])
        self.assertEqual(_rows("Stock", order), [])

    def test_order_requires_products_and_quantity_not_below_produced(self):
        order = self._order()
        self._put_stock(order, self.material, 10, 200)
        order.products[0].produced_qty = 3
        with self.assertRaises(frappe.ValidationError) as ctx:
            order.submit()
        self.assertIn("менша за вже випущену", str(ctx.exception))

    # ------------------------------------------------------------ Material Allocation

    def _allocation(self, order=None, submit=False, **values):
        from beeone_app.tests.factories.products import make_item

        order = order or self._order()
        products = values.pop(
            "products",
            [
                {"item": make_item().name, "qty": 1, "share_percent": 33.3333},
                {"item": make_item().name, "qty": 1, "share_percent": 33.3333},
                {"item": make_item().name, "qty": 1, "share_percent": 33.3334},
            ],
        )
        costs = values.pop("costs", [{"cost_element": "materials", "balance": 100, "amount": 100}])
        doc = frappe.get_doc(
            {
                "doctype": "Material Allocation",
                "posting_date": "2026-06-20",
                "organization": order.organization,
                "production_order": order.name,
                "department": order.department,
                "costs": costs,
                "products": products,
                **values,
            }
        ).insert(ignore_permissions=True)
        if submit:
            doc.submit()
        return doc

    def test_allocation_writes_work_in_progress(self):
        doc = self._allocation(submit=True)
        rows = _rows("Work In Progress", doc)
        expense = [r for r in rows if r.direction == "expense"]
        receipt = [r for r in rows if r.direction == "receipt"]
        self.assertEqual(len(expense), 3)
        self.assertEqual(len(receipt), 3)
        self.assertTrue(all(not r.product for r in expense))
        self.assertEqual(sorted(r.product for r in receipt), sorted(p.item for p in doc.products))
        self.assertEqual([r.amount for r in receipt], [33.33, 33.33, 33.34])
        self.assertEqual(round(sum(r.amount for r in rows), 2), 0)
        self.assertTrue(all(r.production_order == doc.production_order and r.cost_element == "materials" for r in rows))
        doc.cancel()
        self.assertEqual(_rows("Work In Progress", doc), [])

    def test_allocation_checks(self):
        from beeone_app.tests.factories.products import make_item

        with self.assertRaises(frappe.ValidationError) as ctx:
            self._allocation(submit=True, costs=[{"cost_element": "materials", "balance": 50, "amount": 100}])
        self.assertIn("перевищує залишок", str(ctx.exception))
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._allocation(submit=True, products=[{"item": make_item().name, "qty": 1, "share_percent": 90}])
        self.assertIn("100 %", str(ctx.exception))

    # ------------------------------------------------------------ Piecework Order

    def _piecework(self, **values):
        """A piecework order; the settings are written without the form checks (a fresh site has no defaults)."""
        from beeone_app.company.settings import clear_settings_cache, get_setting
        from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
        from beeone_app.tests.factories.payroll import make_employee
        from beeone_app.tests.factories.products import make_item

        organization = values.pop("organization", None) or make_organization().name
        settings = {"use_payroll": 1, "use_piecework": 1, "accounting_start_date": "2026-01-01", "default_organization": organization}
        if not get_setting("accounting_currency"):
            settings["accounting_currency"] = make_currency("UAH").name
        for fieldname, value in settings.items():
            frappe.db.set_single_value("BeeOne Settings", fieldname, value)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        item = make_item(item_type="service")
        doc = {
            "doctype": "Piecework Order",
            "posting_date": "2026-03-10",
            "organization": organization,
            "department": make_business_unit(unit_type="department").name,
            "works": [
                {
                    "employee": make_employee(organization=organization).name,
                    "item": item.name,
                    "uom": item.stock_uom,
                    "conversion_factor": 1,
                    "qty": 2,
                    "rate": 10,
                }
            ],
            **values,
        }
        return frappe.get_doc(doc).insert(ignore_permissions=True)

    def test_piecework_order_writes_worked_time(self):
        order = self._piecework()
        order.submit()
        rows = _rows("Worked Time Register", order)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.record_kind, "piecework")
        self.assertEqual(row.employee, order.works[0].employee)
        self.assertEqual(row.item, order.works[0].item)
        self.assertEqual((row.piece_qty, row.piece_amount, row.hours), (2, 20, 0))
        self.assertEqual(str(row.posting_date), "2026-03-10")
        order.cancel()
        self.assertEqual(_rows("Worked Time Register", order), [])

    def test_piecework_order_of_a_production_order(self):
        production = self._order()
        order = self._piecework(organization=production.organization, order=production.name)
        order.submit()
        row = _rows("Worked Time Register", order)[0]
        self.assertEqual((row.order_type, row.order), ("Production Order", production.name))

    def test_paid_piecework_order_cannot_be_unposted(self):
        order = self._piecework()
        order.submit()
        order.db_set("state", "paid")
        with self.assertRaises(frappe.ValidationError) as ctx:
            order.reload().cancel()
        self.assertIn("Наряд оплачено", str(ctx.exception))
        self.assertEqual(len(_rows("Worked Time Register", order)), 1)

    # ------------------------------------------------------------ Budget

    def _result_account(self, code):
        from beeone_app.tests.factories.finance import make_management_account

        existing = frappe.db.get_value("Management Account", {"code": code, "account_type": "result"}, "name")
        return existing or make_management_account(code=code, title=f"Рахунок {code}", account_type="result").name

    def _item(self, kind):
        from beeone_app.tests.factories.finance import make_income_expense_item

        account = self._result_account("60" if kind == "income" else "70")
        return make_income_expense_item(item_kind=kind, management_account=account).name

    def _budget(self, kind="income_expense", periodicity="month", lines=None, **values):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.money import make_cash_flow_item

        scenario = frappe.get_doc(
            {"doctype": "Planning Scenario", "code": f"S{frappe.generate_hash(length=6)}", "title": "Plan", "periodicity": periodicity}
        ).insert(ignore_permissions=True)
        self.scenario = scenario.name
        self.organization = values.pop("organization", None) or make_organization().name
        if lines is None:
            if kind == "income_expense":
                self.income = self._item("income")
                self.expense = self._item("expense")
                lines = [
                    {"period": "2026-05-01", "income_expense_item": self.income, "amount": 500},
                    {"period": "2026-06-01", "income_expense_item": self.expense, "amount": 300},
                ]
            else:
                self.flow = make_cash_flow_item(direction="payment").name
                # А1 of docs/бюджетування/бюджет.md: the period of a line is a step of the scenario
                step = "2026-04-01" if periodicity == "quarter" else "2026-05-01"
                lines = [{"period": step, "cash_flow_item": self.flow, "amount": 40}]
        return frappe.get_doc(
            {
                "doctype": "Budget",
                "posting_date": "2026-04-30",
                "budget_kind": kind,
                "organization": self.organization,
                "scenario": scenario.name,
                "period_from": "2026-05-01",
                "period_to": "2026-06-30",
                "lines": lines,
                **values,
            }
        ).insert(ignore_permissions=True)

    def test_budget_writes_register_and_state(self):
        budget = self._budget()
        budget.submit()
        rows = _rows("Budget Register", budget)
        self.assertEqual([(r.direction, r.amount, str(r.plan_period)) for r in rows],
                         [("income", 500, "2026-05-01"), ("expense", 300, "2026-06-01")])
        self.assertEqual(rows[0].item, self.income)
        self.assertEqual(rows[0].item_type, "Income Expense Item")
        self.assertEqual(rows[0].scenario, self.scenario)
        self.assertEqual(frappe.db.get_value("Budget", budget.name, "state"), "approved")
        budget.cancel()
        self.assertEqual(_rows("Budget Register", budget), [])
        self.assertEqual(frappe.db.get_value("Budget", budget.name, "state"), "draft")

    def test_budget_quarter_and_cash_flow_direction(self):
        budget = self._budget(kind="cash_flow", periodicity="quarter")
        budget.submit()
        row = _rows("Budget Register", budget)[0]
        self.assertEqual((row.direction, str(row.plan_period)), ("payment", "2026-04-01"))

    def test_second_budget_on_the_same_period_is_refused(self):
        first = self._budget()
        first.submit()
        second = frappe.get_doc(first.as_dict(no_default_ref_doc=True) if False else {
            "doctype": "Budget",
            "posting_date": "2026-04-30",
            "budget_kind": "income_expense",
            "organization": first.organization,
            "scenario": first.scenario,
            "period_from": "2026-05-01",
            "period_to": "2026-06-30",
            "lines": [{"period": "2026-05-01", "income_expense_item": self.income, "amount": 1}],
        }).insert(ignore_permissions=True)
        with self.assertRaises(frappe.ValidationError) as ctx:
            second.submit()
        self.assertIn(first.name, str(ctx.exception))

    def test_budget_requires_lines(self):
        budget = self._budget(lines=[])
        with self.assertRaises(frappe.ValidationError):
            budget.submit()
