# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Залишки товарів: упр. і бух.», «Взаєморозрахунки: упр. і бух.»: both books side by side and the documents of the difference."""

import frappe
from frappe.utils import today

from beeone_app.counterparties.page.counterparty_catalog.counterparty_catalog import settlement_accounts
from beeone_app.ledger.report.settlements_both_books import settlements_both_books as settlements
from beeone_app.ledger.report.stock_both_books import stock_both_books as stock
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_business_unit, make_organization
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.inventory import put_record
from beeone_app.tests.factories.ledger import make_ledger_entry
from beeone_app.tests.factories.products import make_item


class BothBooksCase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.org = make_organization().name

    def entry(self, account_dr, account_cr, amount, dr=(), cr=(), **values):
        for side, levels in (("dr", dr), ("cr", cr)):
            for i, (kind, value) in enumerate(levels, 1):
                values.update({f"subconto_{side}_{i}": value, f"subconto_{side}_kind_{i}": kind})
        return make_ledger_entry(account_dr, account_cr, amount, organization=self.org, **values)

    def as_role(self, *roles):
        user = frappe.get_doc({"doctype": "User", "email": f"{frappe.generate_hash(length=8)}@example.com", "first_name": "Т",
                               "last_name": "Т", "send_welcome_email": 0, "roles": [{"role": r} for r in roles]})
        user.insert(ignore_permissions=True)
        frappe.set_user(user.name)
        self.addCleanup(frappe.set_user, "Administrator")


class TestStockBothBooks(BothBooksCase):
    def setUp(self):
        super().setUp()
        self.group = make_item(is_group=1).name
        self.same = make_item(parent_item=self.group).name
        self.differs = make_item(parent_item=self.group).name
        warehouse = make_business_unit(unit_type="warehouse").name
        for item, qty, amount in ((self.same, 10, 100), (self.differs, 5, 50)):
            put_record("Stock", "receipt", organization=self.org, warehouse=warehouse, item=item, qty=qty, amount=amount)
        self.entry("281", "631", 100, dr=[("item", self.same)], qty_dr=10)
        self.entry("281", "631", 30, dr=[("item", self.differs)], qty_dr=3)

    def report(self, **filters):
        return stock.execute({"date": today(), "organization": self.org, **filters})

    def test_both_books_and_the_difference(self):
        _columns, rows, _m, _c, summary = self.report()
        by = {r.get("item"): r for r in rows}
        self.assertEqual([by[self.same][f] for f in stock.FIELDS], [10, 10, 0, 100, 100, 0])
        self.assertEqual([by[self.differs][f] for f in stock.FIELDS], [5, 3, 2, 50, 30, 20])
        self.assertEqual([rows[-1][f] for f in stock.FIELDS], [15, 13, 2, 150, 130, 20])
        self.assertEqual(summary[0]["value"], 1)

    def test_only_difference_keeps_the_totals(self):
        rows = self.report(only_diff=1)[1]
        self.assertEqual([r.get("item") for r in rows], [self.differs, None])
        self.assertEqual(rows[-1]["m_qty"], 15)

    def test_group_filter_levels_and_accounts(self):
        rows = self.report(item=self.group, by_group=1, by_account=1)[1]
        self.assertEqual((rows[0]["is_group"], rows[0]["m_qty"], rows[0]["a_qty"]), (1, 15, 13))
        accounts = [r for r in rows if r.get("account")]
        self.assertEqual([(r["account"], r["indent"]) for r in accounts], [("281", 2), ("281", 2)])

    def test_the_balance_is_of_the_chosen_day(self):
        self.assertEqual(self.report(date="2000-01-01")[1], [])

    def test_a_restricted_user_sees_only_his_organization(self):
        other = make_organization().name
        self.as_role("Бухгалтер")
        user = frappe.session.user
        frappe.set_user("Administrator")
        frappe.get_doc({"doctype": "User Permission", "user": user, "allow": "Organization", "for_value": other}).insert()
        frappe.set_user(user)
        with self.assertRaises(frappe.PermissionError):
            self.report()
        self.assertEqual(stock.execute({"date": today()})[1], [])

    def test_documents_explain_the_difference(self):
        result = stock.get_documents(self.differs, today(), self.org)
        self.assertEqual(sum(r["d_qty"] for r in result["rows"]), 2)
        self.assertEqual(sum(r["d_amount"] for r in result["rows"]), 20)

    def test_both_sides_must_be_readable(self):
        self.as_role("Комірник")
        with self.assertRaises(frappe.PermissionError):
            self.report()

    def test_cost_needs_its_right(self):
        self.as_role("Бухгалтер")
        columns, rows = self.report()[:2]
        self.assertNotIn("m_amount", [c["fieldname"] for c in columns])
        self.assertFalse([r for r in rows if "m_amount" in r or "d_amount" in r])
        self.assertNotIn("d_amount", stock.get_documents(self.differs, today(), self.org)["rows"][0])


class TestSettlementsBothBooks(BothBooksCase):
    def setUp(self):
        super().setUp()
        self.customer = make_counterparty().name
        self.contract, self.other = (
            make_counterparty_contract(counterparty=self.customer, organization=self.org, contract_kind="with_customer").name for _ in range(2)
        )
        dims = {"organization": self.org, "counterparty": self.customer}
        put_record("Customer Settlements", "receipt", settlement_type="debt", amount=500, contract=self.contract, **dims)
        put_record("Customer Settlements", "receipt", settlement_type="advance", amount=200, contract=self.other, **dims)
        self.entry("361", "702", 500, dr=[("counterparty", self.customer), ("contract", self.contract)])

    def report(self, **filters):
        return settlements.execute({"date": today(), "organization": self.org, **filters})[1]

    def test_both_books_and_the_difference(self):
        rows = self.report()
        self.assertEqual([r.get("counterparty") for r in rows], [self.customer, None])
        self.assertEqual([rows[0][f] for f in settlements.FIELDS], [500, 200, 300, 500, 0, 500, -200])

    def test_contracts_and_accounts(self):
        rows = self.report(by_contract=1, by_account=1)
        self.assertEqual({r["contract"]: r["difference"] for r in rows if r.get("contract")}, {self.contract: 0, self.other: -200})
        self.assertEqual([(r["account"], r["a_dr"], r["indent"]) for r in rows if r.get("account")], [("361", 500, 2)])
        self.assertEqual([(r["account"], r["indent"]) for r in self.report(by_account=1) if r.get("account")], [("361", 1)])

    def test_supplier_debt_is_what_we_owe(self):
        supplier = make_counterparty(is_customer=0, is_supplier=1).name
        contract = make_counterparty_contract(counterparty=supplier, organization=self.org, contract_kind="with_supplier").name
        put_record("Supplier Settlements", "receipt", settlement_type="debt", amount=300, organization=self.org, counterparty=supplier, contract=contract)
        self.entry("281", "631", 300, cr=[("counterparty", supplier), ("contract", contract)])
        row = self.report(counterparty=supplier)[0]
        self.assertEqual([row[f] for f in settlements.FIELDS], [0, 300, -300, 0, 300, -300, 0])

    def test_documents_explain_the_difference_with_subaccounts(self):
        sub = frappe.get_all("Ledger Account", filters={"parent_account": ["in", settlement_accounts()]}, pluck="name", limit=1)
        if sub:
            self.entry(sub[0], "702", 70, dr=[("counterparty", self.customer), ("contract", self.contract)])
        row = self.report()[0]
        found = settlements.get_documents(self.customer, today(), self.org)["rows"]
        self.assertAlmostEqual(sum(r["d_amount"] for r in found), row["difference"], 2)

    def test_both_registers_must_be_readable(self):
        self.as_role("Бухгалтер")
        with self.assertRaises(frappe.PermissionError):
            self.report()
