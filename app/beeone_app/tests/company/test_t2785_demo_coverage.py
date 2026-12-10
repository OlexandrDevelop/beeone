"""T-2785: перевірки повного демонабору на сайті з уже згенерованим `medium` (`bench beeone demo --app beeone_app --scale medium`).

Без згенерованих даних наповнення пропускається (skip); інвентар об'єктів і самі перевірки списків — завжди.
"""

import unittest

import frappe
from frappe.utils import get_first_day, nowdate

from beeone_app.company import first_run
from beeone_app.company.first_run import DEMO_TAG
from beeone_app.company.demo_data.coverage import REGISTER_NOT_KEPT, UNAVAILABLE, inventory, report

# мінімум записів на тип: звичайні документи — 10, рідкісні й природно поодинокі — менше
MINIMUMS = {
    "Customer Order": 20, "Supplier Order": 10, "Sales Shipment": 50, "Purchase Receipt": 30, "Cash Receipt": 10,
    "Cash Payment": 10, "Bank Receipt": 10, "Bank Payment": 10, "Employee": 12, "Vacation": 10,
    "Sick Leave": 10, "Business Trip": 10, "Payroll Statement": 10, "Payroll Accrual": 1, "Payroll Deposit": 3,
    "Hire Transfer Dismissal": 10, "Lead": 10, "CRM Event": 10, "Task Entry": 10, "Contact Person": 5,
    "Fixed Asset": 5, "Loan": 5, "Loan Interest Accrual": 5, "Asset Revaluation": 1, "Asset Disposal": 5,
    "Leased Asset Receipt": 5, "Rent Accrual": 5, "Lease Interest Accrual": 10, "Depreciation": 1,
    "Special Wear Issue": 5, "Special Wear Return": 5, "Special Wear Writeoff": 5,
    "Time Sheet Entry": 10, "Piecework Order": 10, "Other Expenses": 10, "Payment Order": 10, "Card Payment": 10,
    "Payment Request": 10, "Budget": 5, "Production Order": 5, "Production": 5, "Material Allocation": 5,
    "Stock Transfer": 10, "Stock Count": 10, "Stock Surplus": 10, "Stock Write-off": 10, "Stock Reservation": 5,
    "Stock Cost Adjustment": 5, "Warehouse Receipt Order": 10, "Warehouse Issue Order": 10,
    "Customer Return": 10, "Supplier Return": 10, "Landed Cost": 5, "Customs Import Declaration": 5,
    "Commission Agent Report": 5, "Consignor Report": 5, "Packaging Return": 10, "Debt Offset": 5,
    "Debt Adjustment": 5, "Reconciliation Act": 10, "Service Act": 10, "Price Setting": 10,
    "Sales Invoice for Payment": 10, "Supplier Invoice for Payment": 10, "Tax Invoice": 10,
    "Incoming Tax Invoice": 10, "Tax Invoice Adjustment": 5, "POS Receipt": 10, "POS Return": 3,
    "POS Cash Movement": 4, "Retail Sales Report Doc": 5, "Expense Report": 5, "Manual Operation": 5,
    "Opening Balance Entry": 4, "Dividend Accrual": 5, "Provision Accrual": 3, "Month Closing": 3,
    "Regulated Report": 5, "Counterparty": 25, "Counterparty Contract": 25, "Employee Certificate": 12,
    "Economic Activity": 10, "Customs Code": 10, "Currency Rate": 10, "Period Lock": 3, "Writ of Execution": 5,
    "Salary Project": 5, "Automatic Discount": 5, "Counterparty Access Group": 5, "Mailing Opt Out": 5,
    # T-2788: доставка — експрес-накладні в усіх станах, два реєстри, одержувачі, кеш емулятора
    "Express Waybill": 17, "Delivery Registry": 2, "Delivery Recipient": 5, "Delivery Service Setting": 1, "Delivery City": 40,
    "Delivery Warehouse": 200,
}


def has_demo() -> bool:
    return bool(frappe.db.exists("Organization", {"_user_tags": ["like", f"%{DEMO_TAG}%"]}))


class TestDemoCoverage(unittest.TestCase):
    def setUp(self):
        if not has_demo():
            self.skipTest("Потрібен сайт із демонабором medium (bench beeone demo --app beeone_app --scale medium)")

    def test_inventory_has_no_unexplained_gaps(self):
        rows = report()
        self.assertEqual(rows["missing"], [], "Бізнес-об'єкти без демоданих і без пояснення")
        self.assertLessEqual(set(rows["empty_registers"]), set(REGISTER_NOT_KEPT), rows["empty_registers"])
        self.assertEqual(set(rows["unavailable"]), set(UNAVAILABLE))

    def test_minimum_counts(self):
        for doctype, minimum in MINIMUMS.items():
            with self.subTest(doctype=doctype):
                self.assertGreaterEqual(frappe.db.count(doctype), minimum)

    def test_delivery_waybills_in_every_state_on_the_emulator_only(self):
        """T-2788: ЕН у різних станах, реєстр «Передано» й відкритий, борг НП, лише емулятор; coverage.py їх враховує."""
        rows = report()["delivery"]
        self.assertEqual(rows["missing_states"], [], rows["states"])
        self.assertEqual(rows["real_settings"], 0)
        self.assertEqual(rows["emulated"], sum(rows["states"].values()))
        self.assertGreaterEqual(rows["registries"], 2)
        self.assertEqual(set(frappe.get_all("Delivery Registry", pluck="state")) & {"handed_over", "created"}, {"handed_over", "created"})
        self.assertGreater(rows["cod_debt"], 0)
        # одна ЕН «зависла» у відділенні понад 3 дні; є прострочений переказ і перекази зі виписки
        self.assertTrue(frappe.db.exists("Express Waybill", {"state": "arrived", "arrived_at": ["<", frappe.utils.add_days(frappe.utils.now_datetime(), -3)]}))
        self.assertGreaterEqual(frappe.db.count("Bank Receipt", {"operation_kind": "from_delivery_service", "docstatus": 1}), 1)
        self.assertTrue(frappe.db.exists("Bank Statement Line", {"line_state": "new", "suggested_kind": ["is", "not set"], "payment_purpose": ["like", "%Переказ коштів за ЕН%"]}))
        self.assertTrue(frappe.db.exists("Customer Return", {"docstatus": 0, "base_shipment": ["in", frappe.get_all("Express Waybill", filters={"state": "refused"}, pluck="sales_shipment")]}))

    def test_nomenclature_has_nested_groups(self):
        item = frappe.qb.DocType("Item")
        leaves = frappe.qb.from_(item).select(item.name, item.parent_item).where(
            (item.is_group == 0) & (item.item_type == "stock")).run(as_dict=True)
        groups = {r.name: r.parent_item for r in frappe.qb.from_(item).select(item.name, item.parent_item).where(
            item.is_group == 1).run(as_dict=True)}
        self.assertGreaterEqual(len([r for r in leaves if r.parent_item]), 50)

        def depth(name):
            level = 0
            while name:
                level += 1
                name = groups.get(name)
            return level

        # кореневі групи, підгрупи й позиції в підгрупах: щонайменше три рівні
        self.assertGreaterEqual(len([g for g, parent in groups.items() if not parent]), 3)
        self.assertGreaterEqual(max(depth(r.parent_item) for r in leaves if r.parent_item), 2)

    def test_counterparties_have_contracts_and_operations(self):
        parties = frappe.get_all("Counterparty", filters={"is_group": 0, "predefined_id": ["is", "not set"],
            "_user_tags": ["like", f"%{DEMO_TAG}%"]}, pluck="name")
        self.assertGreaterEqual(len(parties), 25)
        for party in parties:
            self.assertTrue(frappe.db.exists("Counterparty Contract", {"counterparty": party}), party)
        for register in ("Customer Settlements", "Supplier Settlements"):
            self.assertGreater(frappe.db.count(register), 100, register)

    def test_orders_show_every_state_and_completion(self):
        for doctype in ("Customer Order", "Supplier Order"):
            states = {frappe.db.get_value(f"{doctype} State", s, "state_group")
                for s in frappe.get_all(doctype, pluck="order_state")}
            self.assertEqual(states, {"open", "in_progress", "completed", "canceled"}, doctype)
        # виконання за відвантаженнями: повне, часткове й жодного
        ordered = dict(frappe.db.sql('select parent, sum(qty) from "tabCustomer Order Inventory" '
            'where parenttype = \'Customer Order\' group by parent'))
        shipped = dict(frappe.db.sql('select s.customer_order, sum(i.qty) from "tabSales Shipment Inventory" i '
            'join "tabSales Shipment" s on s.name = i.parent where s.docstatus = 1 and s.customer_order is not null '
            'group by s.customer_order'))
        coverage = {("none" if not shipped.get(o) else "full" if shipped[o] >= q else "part") for o, q in ordered.items()}
        self.assertEqual(coverage, {"none", "part", "full"})

    def test_cash_personnel_and_payments_show_different_states(self):
        self.assertTrue({"customer_payment"} <= set(frappe.get_all("Cash Receipt", pluck="operation_kind")))
        self.assertTrue({"supplier_payment", "payroll"} <= set(frappe.get_all("Cash Payment", pluck="operation_kind")))
        self.assertEqual(set(frappe.get_all("Hire Transfer Dismissal", pluck="operation_kind")),
            {"hire", "transfer", "dismissal"})
        self.assertEqual(set(frappe.get_all("Employee", pluck="state")) & {"working", "dismissed"}, {"working", "dismissed"})
        self.assertTrue({"annual_main", "unpaid"} <= set(frappe.get_all("Vacation", pluck="vacation_kind")))
        self.assertTrue({"draft", "approved"} <= set(frappe.get_all("Payroll Statement", pluck="state")))
        self.assertTrue({"planned", "in_progress", "completed"} <= set(frappe.get_all("Production Order", pluck="state")))
        self.assertTrue({"draft", "approved"} <= set(frappe.get_all("Budget", pluck="state")))

    def test_posted_documents_have_ledger_entries_and_nothing_is_cancelled(self):
        for doctype in ("Customer Order", "Sales Shipment", "Purchase Receipt", "Cash Payment", "Bank Receipt",
                "Payroll Accrual", "Vacation", "Landed Cost", "Debt Offset", "Packaging Return", "Opening Balance Entry"):
            with self.subTest(doctype=doctype):
                self.assertEqual(frappe.db.count(doctype, {"docstatus": 2}), 0)
                self.assertGreater(frappe.db.count(doctype, {"docstatus": 1}), 0)
        for doctype in ("Sales Shipment", "Purchase Receipt", "Cash Payment", "Payroll Accrual", "Dividend Accrual"):
            name = frappe.db.get_value(doctype, {"docstatus": 1}, "name")
            self.assertTrue(frappe.db.exists("Ledger Entry", {"registrar_type": doctype, "registrar": name}), doctype)

    def test_reports_are_meaningful(self):
        from frappe.desk.query_report import run

        org = frappe.db.get_value("Organization", {"_user_tags": ["like", f"%{DEMO_TAG}%"]}, "name")
        start = str(get_first_day(frappe.utils.add_months(nowdate(), -3)))
        trial = run("Ledger Trial Balance", filters={"organization": org, "from_date": start, "to_date": nowdate()})["result"]
        top = [r for r in trial if isinstance(r, dict) and not r.get("indent") and r.get("account_code")]
        self.assertGreater(len(top), 10)
        self.assertEqual(round(sum(float(r["turnover_dr"] or 0) for r in top), 2),
            round(sum(float(r["turnover_cr"] or 0) for r in top), 2))
        for name, filters, minimum in (
                ("Stock Balance Report", {"organization": org, "date_from": start, "date_to": nowdate()}, 50),
                ("Sales Report", {"organization": org, "date_from": start, "date_to": nowdate()}, 50)):
            with self.subTest(report=name):
                self.assertGreaterEqual(len(run(name, filters=filters)["result"]), minimum)

    def test_no_real_external_sendings(self):
        for device in frappe.get_all("Fiscal Device Setting", fields=["provider", "test_mode"]):
            self.assertEqual(device.provider, "emulator")
            self.assertTrue(device.test_mode)
        for doctype in ("Signed Document", "Campaign Mailing", "Payslip Mailing", "Bank Exchange Run",
                "OneC Sync Packet", "MEDoc Export Log", "Currency Rate Import", "Payroll Bank Export"):
            if frappe.db.table_exists(doctype):
                self.assertEqual(frappe.db.count(doctype), 0, doctype)
        # ПН ніколи не бувають підписані чи відправлені; жоден чек не фіскалізований
        self.assertEqual(frappe.db.count("Tax Invoice", {"erpn_status": ["in", ["signed", "sent", "suspended", "rejected"]]}), 0)
        self.assertEqual(frappe.db.count("POS Receipt", {"receipt_status": ["in", ["fiscalized", "offline_pending"]]}), 0)
        self.assertEqual(frappe.db.count("Email Queue", {"status": "Sent"}), 0)

    def test_repeated_generation_does_not_duplicate(self):
        before = frappe.db.count("Organization")
        with self.assertRaises(frappe.ValidationError):
            first_run.demo_generate({"months": 3}, 1)
        self.assertEqual(frappe.db.count("Organization"), before)

    def test_loans_use_posting_accounts(self):
        for account in frappe.get_all("Loan", pluck="ledger_account"):
            self.assertFalse(frappe.db.get_value("Ledger Account", account, "is_group"))

    def test_asset_examples_validate_through_their_controllers(self):
        for dt in ("Asset Revaluation", "Leased Asset Receipt", "Leased Asset Return", "Rent Accrual"):
            with self.subTest(doctype=dt):
                name = frappe.db.get_value(dt, {}, "name")
                self.assertIsNotNone(name)
                frappe.get_doc(dt, name).validate()


class TestDemoInventory(unittest.TestCase):
    def test_inventory_lists_all_business_objects(self):
        rows = inventory()
        self.assertGreater(len(rows), 200)
        self.assertEqual(len(rows), len({r["doctype"] for r in rows}))
        self.assertTrue(all(r["status"] in {"data", "service", "missing", "derived", "unavailable"} for r in rows))

    def test_every_exception_has_a_reason(self):
        for row in inventory():
            if row["status"] in ("service", "derived", "unavailable"):
                self.assertTrue(row["reason"], row["doctype"])
