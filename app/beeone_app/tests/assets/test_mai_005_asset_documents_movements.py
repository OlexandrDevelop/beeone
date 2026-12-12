# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2257: posting of the asset documents. Source of truth: docs/майно/прийняття-до-обліку.md, переміщення-майна.md,
списання-майна.md, інвентаризація-майна.md («Рухи по регістрах»): posting writes the registers, unposting removes the
movements, reposting rewrites them; the registers are declared by `ensure_movement_registers` from core/registration.py."""

import frappe
from frappe.beeone.registers import meta

from beeone_app.core import registration
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.assets import make_fixed_asset
from beeone_app.tests.factories.company import make_business_unit, make_organization
from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
from beeone_app.tests.factories.inventory import balance, put_stock
from beeone_app.tests.factories.products import make_item

DATE = "2026-03-15"


def _rows(register, doc, fields):
    return frappe.get_all(
        register, filters={"registrar_type": doc.doctype, "registrar": doc.name}, fields=fields, order_by="creation, name",
        limit=0,
    )


def _new(doctype, **values):
    return frappe.get_doc({"doctype": doctype, "posting_date": DATE, "posting_time": "10:00:00", **values}).insert(
        ignore_permissions=True
    )


class TestAssetDocumentsMovements(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_currency

        if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_currency", make_currency().name)
        if not frappe.db.get_single_value("BeeOne Settings", "accounting_start_date"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_start_date", "2026-01-01")
        frappe.db.set_single_value("BeeOne Settings", "use_fixed_assets", 1)
        clear_settings_cache()
        from beeone_app.finance.data.management_accounts import ensure_management_accounts

        ensure_management_accounts()
        self.org = make_organization().name
        self.dep_a = make_business_unit(unit_type="department").name
        self.dep_b = make_business_unit(unit_type="department").name
        self.line = make_business_line().name
        self.expense = make_income_expense_item().name

    def _acquire(self, kind="from_investments", group="machinery", **values):
        asset = make_fixed_asset(asset_group=group).name
        row = {"asset": asset, "cost": 1000, "opening_depreciation": 100, "commissioning_date": DATE, "depreciation_method": "straight_line",
            "useful_life_months": 24, "liquidation_value": 10, "income_expense_item": self.expense,
            "business_line": self.line, **values}
        doc = _new("Asset Acquisition", organization=self.org, operation_kind=kind, department=self.dep_a,
            assets=[row], **({"warehouse": values.pop("warehouse")} if "warehouse" in values else {}))
        doc.submit()
        return doc, asset

    def test_registers_declared_by_registration(self):
        for doctype, registers in (("Asset Acquisition", ["Asset Balance", "Stock", "Stock In Warehouses"]),
                ("Asset Transfer", ["Asset Balance"]), ("Asset Disposal", ["Asset Balance", "Income Expense"])):
            frappe.db.delete("Document Movements Register", {"parent": doctype})
            frappe.db.delete("Document Movements", {"name": doctype})
            meta.clear_cache()
            registration.ensure_all()
            declared = meta.movement_registers(doctype)
            for register in registers:
                self.assertIn(register, declared, doctype)
        self.assertEqual(meta.movement_registers("Asset Count"), [])

    def test_acquisition_from_investments(self):
        doc, asset = self._acquire()
        rows = _rows("Asset Balance", doc, ["asset", "department", "cost", "depreciation", "qty"])
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].asset, rows[0].department, rows[0].cost, rows[0].depreciation, rows[0].qty),
            (asset, self.dep_a, 1000, 100, 1))
        params = frappe.get_all("Asset Depreciation Params", filters={"organization": self.org, "asset": asset},
            fields=["valid_from", "useful_life_months", "business_line"])
        self.assertEqual(str(params[0].valid_from), "2026-03-01")
        self.assertEqual((params[0].useful_life_months, params[0].business_line), (24, self.line))
        self.assertEqual(frappe.db.get_value("Fixed Asset", asset, "asset_state"), "in_use")
        entries = _rows("Management Entry", doc, ["debit_account", "credit_account", "amount"])
        self.assertEqual(sorted(e.amount for e in entries), [100, 1000])

    def test_acquisition_from_inventory_takes_the_cost_of_the_stock(self):
        """T-2827: 2 of 5 units at 500 cost 200; a typed cost 250 is refused, the register of the stock gets the cost of the stock."""
        warehouse = make_business_unit(unit_type="warehouse").name
        item = make_item()
        put_stock(self.org, warehouse, item.name, 5, amount=500)
        asset = make_fixed_asset().name
        doc = _new("Asset Acquisition", organization=self.org, operation_kind="from_inventory", warehouse=warehouse,
            department=self.dep_a, assets=[{"asset": asset, "item": item.name, "uom": item.stock_uom, "qty": 2, "cost": 250,
            "commissioning_date": DATE, "depreciation_method": "straight_line", "useful_life_months": 12,
            "income_expense_item": self.expense, "business_line": self.line}])
        with self.assertRaisesRegex(frappe.ValidationError, "не збігається з собівартістю запасів"):
            doc.submit()
        doc.reload()
        doc.assets[0].cost = 200
        doc.save()
        doc.submit()
        self.assertEqual([r.amount for r in _rows("Stock", doc, ["amount"])], [-200])

    def test_acquisition_from_inventory_writes_stock(self):
        warehouse = make_business_unit(unit_type="warehouse").name
        item = make_item()
        put_stock(self.org, warehouse, item.name, 5, amount=500)
        asset = make_fixed_asset().name
        doc = _new("Asset Acquisition", organization=self.org, operation_kind="from_inventory", warehouse=warehouse,
            department=self.dep_a, assets=[{"asset": asset, "item": item.name, "uom": item.stock_uom, "qty": 2, "cost": 200, "commissioning_date": DATE,
            "depreciation_method": "straight_line", "useful_life_months": 12, "income_expense_item": self.expense,
            "business_line": self.line}])
        doc.submit()
        stock = _rows("Stock", doc, ["qty", "amount", "warehouse", "item"])
        self.assertEqual([(r.qty, r.amount, r.warehouse, r.item) for r in stock], [(-2, -200, warehouse, item.name)])
        self.assertEqual(len(_rows("Stock In Warehouses", doc, ["qty"])), 1)
        self.assertEqual(balance("Stock", organization=self.org, warehouse=warehouse, item=item.name)["qty"], 3)
        self.assertEqual(len(_rows("Asset Balance", doc, ["cost"])), 1)
        doc.cancel()
        self.assertEqual(balance("Stock", organization=self.org, warehouse=warehouse, item=item.name)["qty"], 5)

    def test_acquisition_cancel_and_repost(self):
        doc, asset = self._acquire()
        doc.reload()
        frappe.db.delete("Asset Balance", {"registrar": doc.name})
        doc.repost()
        self.assertEqual(len(_rows("Asset Balance", doc, ["cost"])), 1)
        self.assertEqual(frappe.db.count("Asset Depreciation Params", {"asset": asset}), 1)
        doc.cancel()
        self.assertEqual(_rows("Asset Balance", doc, ["cost"]), [])
        self.assertEqual(_rows("Management Entry", doc, ["amount"]), [])
        self.assertEqual(frappe.db.count("Asset Depreciation Params", {"asset": asset}), 0)
        self.assertEqual(frappe.db.get_value("Fixed Asset", asset, "asset_state"), "not_accepted")

    def test_transfer(self):
        acquisition, asset = self._acquire()
        doc = _new("Asset Transfer", organization=self.org, department_to=self.dep_b,
            assets=[{"asset": asset, "department_from": self.dep_a, "department_to": self.dep_b}])
        doc.submit()
        rows = _rows("Asset Balance", doc, ["department", "cost", "depreciation", "qty", "direction"])
        self.assertEqual(sorted((r.direction, r.department, r.cost, r.depreciation, r.qty) for r in rows),
            sorted([("expense", self.dep_a, -1000, -100, -1), ("receipt", self.dep_b, 1000, 100, 1)]))
        self.assertEqual(balance("Asset Balance", organization=self.org, asset=asset, department=self.dep_b)["qty"], 1)
        from beeone_app.assets.report.asset_register_report.asset_register_report import execute as statement
        from beeone_app.assets.report.fixed_asset_card.fixed_asset_card import execute as card

        report_filters = {"organization": self.org, "asset": asset,
                          "period_from": "2026-03-01", "period_to": "2026-03-31"}
        rows = statement(report_filters)[1]
        self.assertEqual(len(rows), 1)
        self.assertEqual([rows[0][key] for key in (
            "cost_opening", "cost_in", "cost_out", "cost_closing", "dep_closing", "residual_closing")],
            [0, 1000, 0, 1000, 100, 900])
        self.assertEqual(rows[0]["department"], self.dep_b)
        cards = card({"organization": self.org, "asset": asset, "report_date": "2026-03-31"})[1]
        self.assertEqual(len(cards), 1)
        self.assertEqual((cards[0]["initial_cost"], cards[0]["accumulated_depreciation"], cards[0]["residual_value"]),
                         (1000, 100, 900))
        transfers = [event for event in cards[0]["movements"] if event["operation"] == "transfer"]
        self.assertEqual(len(transfers), 1, "two transfer legs must produce one historical event")
        self.assertEqual((transfers[0]["cost_change"], transfers[0]["depreciation_change"]), (0, 0))
        self.assertEqual(statement(dict(report_filters, period_to="2026-03-14"))[1], [])
        doc.cancel()
        self.assertEqual(_rows("Asset Balance", doc, ["cost"]), [])
        doc.reload()
        doc.docstatus = 1
        doc.repost()
        self.assertEqual(len(_rows("Asset Balance", doc, ["cost"])), 2)

    def test_transfer_from_wrong_department_is_refused(self):
        _acquisition, asset = self._acquire()
        # Use distinct endpoints: otherwise draft validation rejects a no-op
        # before the posting-time wrong-source-department check can be exercised.
        doc = _new("Asset Transfer", organization=self.org, department_to=self.dep_a,
            assets=[{"asset": asset, "department_from": self.dep_b, "department_to": self.dep_a}])
        with self.assertRaises(frappe.ValidationError):
            doc.submit()

    def test_disposal(self):
        # T-2816: the row is calculated from the register; «50 % + 50 %» — the second half (1000 − 10) / 2 at the disposal;
        # T-2827: the disposal is in the month of the commissioning, so it takes the first half too: 495 + 495 = 990, more
        # than what is left of the cost after the opening depreciation 100, the rest 900 is the cap, the residual is 0
        _acquisition, asset = self._acquire(group="low_value", depreciation_method="once_50_50")
        doc = _new("Asset Disposal", organization=self.org, operation_kind="write_off", reason="Знос", income_expense_item=self.expense,
            business_line=self.line, assets=[{"asset": asset}])
        row = doc.assets[0]
        self.assertEqual((row.department, row.cost, row.depreciation_before, row.final_depreciation, row.residual_value),
            (self.dep_a, 1000, 100, 900, 0))
        doc.submit()
        rows = _rows("Asset Balance", doc, ["cost", "depreciation", "qty", "direction"])
        self.assertEqual(sorted((r.direction, r.cost, r.depreciation, r.qty) for r in rows),
            sorted([("receipt", 0, 900, 0), ("expense", -1000, -1000, -1)]))
        self.assertEqual(balance("Asset Balance", organization=self.org, asset=asset)["qty"], 0)
        income = _rows("Income Expense", doc, ["expense", "income_expense_item"])
        # no residual is left; the depreciation of the disposal (900, the item of the depreciation parameters) is the expense
        self.assertEqual([(r.expense, r.income_expense_item) for r in income], [(900, self.expense)])
        self.assertEqual(frappe.db.get_value("Fixed Asset", asset, "asset_state"), "disposed")
        doc.cancel()
        self.assertEqual(_rows("Asset Balance", doc, ["cost"]), [])
        self.assertEqual(_rows("Income Expense", doc, ["expense"]), [])
        self.assertEqual(frappe.db.get_value("Fixed Asset", asset, "asset_state"), "in_use")

    def test_asset_count_writes_no_register(self):
        asset = make_fixed_asset().name
        doc = _new("Asset Count", organization=self.org, department=self.dep_a, assets=[{"asset": asset, "department": self.dep_a, "accounting_qty": 1, "actual_qty": 1, "deviation_qty": 0, "residual_value": 0, "deviation_amount": 0}])
        doc.submit()
        for register in ("Asset Balance", "Income Expense", "Stock"):
            self.assertEqual(_rows(register, doc, ["name"]), [])
