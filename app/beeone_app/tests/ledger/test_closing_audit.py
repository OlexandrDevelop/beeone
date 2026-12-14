# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2819: the defects of the month closing found by the audit of 2026-12-11 (docs/бухоблік/закриття-періоду.md,
docs/фінанси/закриття-місяця.md, docs/бухоблік/звіт-експрес-перевірка.md).

Scenarios on March 2026: a month with production (the overhead 91 reaches the output 26 and the cost of sales 901), a month of
services without output (91 is closed to 903), a markdown of a fixed asset (975 is closed to 793), the subaccounts of the user,
the netted balance of 79 by one entry to 441 / 442; К0 needs the closings «closed» and sees the documents without entries;
the express check of the cash is per cash box; the management closing accrues the depreciation before the cost, closes the
months in order and returns the previous lock date on the cancel.
"""

from decimal import Decimal

import frappe

from beeone_app.ledger.closing import step_k0, step_k3, step_k4, step_k5
from beeone_app.ledger.install import (
    install_accounts_class12, install_accounts_class34, install_accounts_class56, install_accounts_class7, install_accounts_class9,
    install_subaccounts, install_subconto_kinds,
)
from beeone_app.ledger.queries import balance
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import make_ledger_account, make_ledger_entry, make_ledger_policy

DAY = "2026-03-10"
PERIOD = "2026-03-01"
END = "2026-03-31"
CLOSING = "Ledger Period Closing"


def _slot(account, kind):
    kinds = frappe.get_all(
        "Ledger Account Subconto", filters={"parent": account, "parenttype": "Ledger Account"}, pluck="subconto_kind",
        order_by="idx",
    )
    return kinds.index(kind) + 1


def _sub(side, account, **values):
    """The raw subconto fields of one side of an entry: the kinds of the account at their slots."""
    fields = {}
    for kind, value in values.items():
        slot = _slot(account, kind)
        fields[f"subconto_{side}_kind_{slot}"] = kind
        fields[f"subconto_{side}_{slot}"] = value
    return fields


def _free_code(prefix):
    """A free code of a user subaccount under the prefix (9491…)."""
    import secrets

    while True:
        code = f"{prefix}{secrets.randbelow(9000) + 1000}"
        if not frappe.db.exists("Ledger Account", code):
            return code


class ClosingAuditCase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        install_subconto_kinds()
        for install in (install_accounts_class12, install_accounts_class34, install_accounts_class56, install_accounts_class7, install_accounts_class9):
            install()
        install_subaccounts()
        self.org = make_organization().name
        # the ledger is kept since January: the entries of the closing are written, February is a month to close first
        make_ledger_policy(organization=self.org, period="2026-01-01")
        self.group, self.service_group = f"NG-{make_tag()}", f"NGS-{make_tag()}"
        self.product, self.warehouse = f"P-{make_tag()}", f"W-{make_tag()}"
        self.item, self.department = f"IE-{make_tag()}", f"D-{make_tag()}"
        self.closing = frappe.get_doc({"doctype": CLOSING, "organization": self.org, "period": PERIOD}).insert(
            ignore_permissions=True
        )

    def _entry(self, dr, cr, amount, dr_sub=None, cr_sub=None, **values):
        return make_ledger_entry(dr, cr, amount, self.org, values.pop("day", DAY), **(dr_sub or {}), **(cr_sub or {}), **values)

    def _overhead(self, amount):
        self._entry("91", "661", amount, _sub("dr", "91", income_expense_item=self.item, department=self.department))

    def _own(self, rule_code):
        rows = frappe.get_all(
            "Ledger Entry",
            {"registrar_type": CLOSING, "registrar": self.closing.name, "rule_code": rule_code},
            ["account_dr", "account_cr", "amount"],
            order_by="line_no",
        )
        result = {}
        for row in rows:
            key = (row.account_dr, row.account_cr)
            result[key] = result.get(key, Decimal(0)) + Decimal(str(row.amount))
        return result

    def _balances(self, predicate):
        """{code: balance} of the not zero balances of the accounts whose code satisfies the predicate."""
        accounts = [name for name in frappe.get_all("Ledger Account", pluck="name") if predicate(name)]
        result = {}
        for row in balance(self.org, accounts, END):
            if round(row["amount"], 2):
                result[row["account"]] = result.get(row["account"], 0) + row["amount"]
        return {account: amount for account, amount in result.items() if round(amount, 2)}


class TestClosingSteps(ClosingAuditCase):
    def test_k4_closes_975_and_the_user_subaccounts(self):
        """AC1: the markdown of a fixed asset (975) and the subaccounts of the user are closed; classes 7–9 have no balance."""
        user_expense = make_ledger_account(code=_free_code("94"), parent_account="94", account_kind="active").name
        user_income = make_ledger_account(code=_free_code("71"), parent_account="71", account_kind="passive").name
        self._entry("975", "104", 500)
        self._entry(user_expense, "311", 100)
        self._entry("311", user_income, 70)
        self._entry("361", "702", 1000)
        self._entry("902", "281", 600)

        step_k4.run_k4(self.closing)

        entries = self._own("К4")
        self.assertEqual(entries.get(("793", "975")), Decimal("500"), entries)
        self.assertEqual(entries.get(("791", user_expense)), Decimal("100"), entries)
        self.assertEqual(entries.get((user_income, "791")), Decimal("70"), entries)
        self.assertEqual(self._balances(lambda code: code[:1] in "79" and not code.startswith("79")), {})
        self.assertEqual(step_k4.target_of("975"), "793")
        self.assertIsNone(step_k4.target_of("791"))
        self.assertIsNone(step_k4.target_of("91"))

    def test_production_overhead_reaches_the_output_and_the_cost_of_sales(self):
        """AC2, production: 91 → 23 → 26, the sold part → 901; 91 and 23 are zero, classes 7–9 closed, 79 → 441 once."""
        self._overhead(300)
        production = _sub("dr", "23", item_category=self.group, income_expense_item=self.item, department=self.department)
        self._entry("23", "201", 1000, production)
        product = {"item": self.product, "warehouse": self.warehouse}
        self._entry("26", "23", 1000, _sub("dr", "26", **product), _sub("cr", "23", item_category=self.group), qty_dr=10)
        self._entry("901", "26", 400, _sub("dr", "901", item_category=self.group), _sub("cr", "26", **product), qty_cr=4)
        self._entry("361", "701", 900, cr_sub=_sub("cr", "701", item_category=self.group))

        step_k3.run_k3(self.closing)

        entries = self._own("К3")
        self.assertEqual(entries, {("23", "91"): Decimal("300"), ("26", "23"): Decimal("300"), ("901", "26"): Decimal("120")})
        self.assertEqual(self._balances(lambda code: code in ("91", "23")), {})
        self.assertEqual(self._balances(lambda code: code == "26"), {"26": 1180 - 400})

        step_k4.run_k4(self.closing)
        self.assertEqual(self._own("К4").get(("791", "901")), Decimal("520"))
        step_k5.run_k5(self.closing)
        # March is the end of a quarter: the profit 380 bears the profit tax 18 % (T-2865), 79 → 441 is the profit after tax
        self.assertEqual(self._own("К4").get(("981", frappe.db.get_value("Tax Kind", {"code": "income_tax"}, "account"))), Decimal("68.4"))
        self.assertEqual(self._own("К5"), {("791", "441"): Decimal("311.6")})
        self.assertEqual(self._balances(lambda code: code[:1] in "79"), {})

    def test_overhead_of_earlier_output_goes_with_the_sale_of_a_later_month(self):
        """AC2: the overhead left on 26 by an earlier К3 is written off by the share sold in the month."""
        product = {"item": self.product, "warehouse": self.warehouse}
        # February: 10 pieces on 26, the overhead 50 of them by К3
        self._entry("26", "23", 1000, _sub("dr", "26", **product), qty_dr=10, day="2026-02-20")
        self._entry("26", "23", 50, _sub("dr", "26", **product), day="2026-02-28", rule_code="К3")
        # March: 5 sold
        self._entry("901", "26", 500, _sub("dr", "901", item_category=self.group), _sub("cr", "26", **product), qty_cr=5)

        entries, messages = step_k3.build_entries(self.closing)

        self.assertEqual(messages, [])
        self.assertEqual([(e["account_dr"], e["account_cr"], e["amount"]) for e in entries], [("901", "26", Decimal("25.00"))])

    def test_services_without_output_close_91_to_903(self):
        """AC2, services: no output — the overhead is the cost of the services of the month, 91 is zero."""
        self._overhead(200)
        self._entry("361", "703", 500, cr_sub=_sub("cr", "703", item_category=self.service_group))

        step_k3.run_k3(self.closing)

        self.assertEqual(self._own("К3"), {("903", "91"): Decimal("200")})
        self.assertEqual(self._balances(lambda code: code == "91"), {})
        step_k4.run_k4(self.closing)
        self.assertEqual(self._balances(lambda code: code[:1] in "79" and not code.startswith("79")), {})

    def test_overhead_without_output_and_services_goes_to_901(self):
        """AC2: no output, no services — Дт 901 Кт 91; a credit balance of 91 the other way round."""
        self._overhead(200)
        entries, _messages = step_k3.build_entries(self.closing)
        self.assertEqual([(e["account_dr"], e["account_cr"], e["amount"]) for e in entries], [("901", "91", Decimal("200"))])

        self._entry("661", "91", 260, cr_sub=_sub("cr", "91", income_expense_item=self.item, department=self.department))
        entries, messages = step_k3.build_entries(self.closing)
        self.assertEqual([(e["account_dr"], e["account_cr"], e["amount"]) for e in entries], [("91", "901", Decimal("60"))])
        self.assertTrue(messages)

    def test_k5_moves_the_netted_79_by_one_entry(self):
        """AC3: 791 profit 1000, 792 loss 300, 793 profit 50 → one entry Дт 791 Кт 441 750, nothing on 442."""
        self._entry("361", "791", 1000)
        self._entry("792", "361", 300)
        self._entry("361", "793", 50)

        step_k5.run_k5(self.closing)

        entries = self._own("К5")
        self.assertEqual(
            entries, {("791", "792"): Decimal("300"), ("793", "791"): Decimal("50"), ("791", "441"): Decimal("750")}
        )
        self.assertEqual([key for key in entries if {"441", "442"} & set(key)], [("791", "441")])
        self.assertEqual(self._balances(lambda code: code.startswith("79")), {})

    def test_k5_loss_goes_to_442_only(self):
        """AC3: the loss of the total — Дт 442 Кт 79х, 441 is not credited."""
        self._entry("361", "791", 1000)
        self._entry("792", "361", 2000)
        self._entry("361", "793", 50)

        entries = step_k5.build_entries(self.closing)

        to_44 = [(e["account_dr"], e["account_cr"], e["amount"]) for e in entries if {"441", "442"} & {e["account_dr"], e["account_cr"]}]
        self.assertEqual(to_44, [("442", "792", Decimal("950"))])


class TestK0AndExpressChecks(ClosingAuditCase):
    def _posted(self, doctype, values, **state):
        doc = frappe.get_doc({"doctype": doctype, "organization": self.org, **values}).insert(ignore_permissions=True)
        frappe.db.set_value(doctype, doc.name, {"docstatus": 1, **state}, update_modified=False)
        return doc.name

    def test_k0_needs_closed_management_and_previous_closings(self):
        """AC5: a management closing in progress and a previous ledger closing with an error do not count."""
        month = frappe.utils.getdate(PERIOD)
        frappe.db.delete(CLOSING, {"name": self.closing.name})
        previous = self._posted(CLOSING, {"period": "2026-02-01"}, closing_state="error")
        management = self._posted("Month Closing", {"period_month": PERIOD, "transfer_to_ledger": 0}, closing_state="in_progress")

        self.assertTrue(step_k0._previous_month_check(self.org, month))
        self.assertTrue(step_k0._management_closing_check(self.org, month))

        frappe.db.set_value(CLOSING, previous, "closing_state", "warning")
        frappe.db.set_value("Month Closing", management, "closing_state", "closed")
        self.assertIsNone(step_k0._previous_month_check(self.org, month))
        self.assertIsNone(step_k0._management_closing_check(self.org, month))

    def test_k0_sees_a_document_without_management_movements(self):
        """AC5: a posted document with ledger movements only (Ledger Operation) and no entries is counted."""
        before = step_k0.documents_without_entries(self.org, PERIOD, END)
        self._posted("Ledger Operation", {"posting_date": DAY, "posting_time": "10:00:00", "operation_content": "Без проводок",
            "document_amount": 100, "entries": [{"account_dr": "201", "account_cr": "401", "amount": 100}]})
        self.assertEqual(step_k0.documents_without_entries(self.org, PERIOD, END), before + 1)
        # an empty or zero document cannot give entries: not counted (T-2847)
        self._posted("Ledger Operation", {"posting_date": DAY, "posting_time": "11:00:00", "operation_content": "Порожня"})
        self.assertEqual(step_k0.documents_without_entries(self.org, PERIOD, END), before + 1)

    def test_cash_limit_is_checked_per_cash_box(self):
        """AC5: a surplus of one cash box does not hide the negative balance of another."""
        from beeone_app.ledger.express_check import cash_limit

        full, empty = f"CB-{make_tag()}", f"CB-{make_tag()}"
        self._entry("301", "361", 1000, _sub("dr", "301", cash_box=full), day="2026-03-05")
        self._entry("361", "301", 300, cr_sub=_sub("cr", "301", cash_box=empty), day="2026-03-06")

        problems = cash_limit(self.org, PERIOD, END)

        self.assertEqual(len(problems), 1, problems)
        self.assertIn(empty, problems[0]["message"])
        self.assertIn("300,00", problems[0]["message"])

    def test_classes_not_closed_checks_91(self):
        """AC2: 91 is checked after the closing (it is closed by К3)."""
        from beeone_app.ledger.express_check import classes_not_closed

        frappe.db.set_value(CLOSING, self.closing.name, {"docstatus": 1, "closing_state": "done"}, update_modified=False)
        self._overhead(100)

        problems = classes_not_closed(self.org, PERIOD, END)

        self.assertEqual([problem["document"] for problem in problems], ["91"], problems)

    def test_retained_earnings_not_netted_after_december(self):
        from beeone_app.ledger.express_check import retained_earnings_not_netted

        frappe.db.delete(CLOSING, {"name": self.closing.name})
        self._posted(CLOSING, {"period": "2026-12-01"}, closing_state="done")
        self._entry("791", "441", 500, day="2026-11-30")
        self._entry("442", "792", 200, day="2026-12-31")

        problems = retained_earnings_not_netted(self.org, "2026-12-01", "2026-12-31")

        self.assertEqual(len(problems), 1, problems)
        self.assertIn("441", problems[0]["message"])


class TestManagementClosing(BeeOneTestCase):
    def test_depreciation_runs_before_the_cost_and_keeps_its_line_numbers(self):
        """AC4: the depreciation is accrued before the cost; the movements written before keep their line ranges."""
        from beeone_app.finance.month_closing import STEPS, line_range
        from beeone_app.tests.factories.closing import make_june_sale, make_month_closing_doc

        self.assertLess(STEPS.index("depreciation"), STEPS.index("cost"))
        self.assertEqual(line_range("cost"), (100001, 200000))
        self.assertEqual(line_range("depreciation"), (300001, 400000))

        closing = make_month_closing_doc(make_june_sale().organization)
        closing.submit()
        closing.reload()
        rows = {row.step: row for row in closing.steps}
        self.assertEqual(rows["depreciation"].step_state, "done", rows["depreciation"].message)
        self.assertEqual(rows["cost"].step_state, "done", rows["cost"].message)
        self.assertLessEqual(rows["depreciation"].finished_at, rows["cost"].started_at)
        self.assertLess(rows["depreciation"].idx, rows["cost"].idx)

    def test_a_month_without_a_closing_stops_the_next_one(self):
        """AC4: April is closed, May has no closing — June is not closed."""
        from beeone_app.finance.month_closing import step_check
        from beeone_app.tests.factories.closing import make_june_sale, make_month_closing_doc

        organization = make_june_sale().organization
        june = make_month_closing_doc(organization)
        self.assertIsNone(step_check._previous_not_closed(june))

        april = make_month_closing_doc(organization, period_month="2026-04-01")
        frappe.db.set_value("Month Closing", april.name, {"docstatus": 1, "closing_state": "closed"}, update_modified=False)
        message, document = step_check._previous_not_closed(june)
        self.assertIn("травень 2026", message)
        self.assertIsNone(document)

        may = make_month_closing_doc(organization, period_month="2026-05-01")
        frappe.db.set_value("Month Closing", may.name, {"docstatus": 1, "closing_state": "in_progress"}, update_modified=False)
        self.assertEqual(step_check._previous_not_closed(june)[1], may.name)
        frappe.db.set_value("Month Closing", may.name, "closing_state", "closed", update_modified=False)
        self.assertIsNone(step_check._previous_not_closed(june))

    def test_cancel_of_the_lock_returns_the_previous_date(self):
        """AC4: the cancel returns the lock date the step found, not the end of the previous month."""
        from beeone_app.finance.month_closing import step_lock
        from beeone_app.tests.factories.closing import make_month_closing_doc

        organization = make_organization().name
        lock = frappe.get_doc(
            {"doctype": "Period Lock", "organization_type": "Organization", "organization": organization, "lock_date": "2026-03-31"}
        ).insert(ignore_permissions=True)
        closing = make_month_closing_doc(organization)

        step_lock.run_lock(closing)
        self.assertEqual(str(frappe.db.get_value("Period Lock", lock.name, "lock_date")), "2026-06-30")
        self.assertEqual(str(frappe.db.get_value("Month Closing", closing.name, "previous_lock_date")), "2026-03-31")
        # a repeated run keeps the date found by the first one
        step_lock.run_lock(closing)
        self.assertEqual(str(closing.previous_lock_date), "2026-03-31")

        step_lock.cancel_lock(closing)
        self.assertEqual(str(frappe.db.get_value("Period Lock", lock.name, "lock_date")), "2026-03-31")

    def test_cancel_of_the_lock_deletes_the_lock_it_created(self):
        from beeone_app.finance.month_closing import step_lock
        from beeone_app.tests.factories.closing import make_month_closing_doc

        organization = make_organization().name
        closing = make_month_closing_doc(organization)

        step_lock.run_lock(closing)
        self.assertTrue(frappe.db.exists("Period Lock", {"organization": organization}))
        step_lock.cancel_lock(closing)
        self.assertFalse(frappe.db.exists("Period Lock", {"organization": organization}))

    def test_cancel_of_a_closing_locked_before_the_previous_date_was_kept(self):
        """AC4: a closing whose lock step ran before `previous_lock_date` existed returns the lock of the earlier closing."""
        from beeone_app.finance.month_closing import step_lock
        from beeone_app.tests.factories.closing import make_month_closing_doc

        organization = make_organization().name
        april = make_month_closing_doc(organization, period_month="2026-04-01")
        frappe.db.set_value("Month Closing", april.name, {"docstatus": 1, "closing_state": "closed"}, update_modified=False)
        frappe.db.set_value("Month Closing Step", {"parent": april.name, "step": "lock"}, "step_state", "done")
        # the lock the June closing set, before it kept the date it found
        lock = frappe.get_doc(
            {"doctype": "Period Lock", "organization_type": "Organization", "organization": organization, "lock_date": "2026-06-30"}
        ).insert(ignore_permissions=True)
        june = make_month_closing_doc(organization)
        frappe.db.set_value("Period Lock", lock.name, "creation", "2026-01-01 00:00:00", update_modified=False)

        step_lock.cancel_lock(june)

        self.assertEqual(str(frappe.db.get_value("Period Lock", lock.name, "lock_date")), "2026-04-30")


class TestNormalCapacity(ClosingAuditCase):
    """T-2866: НП(С)БО 16 п. 16 — the fixed overhead above actual output / normal capacity is the cost of sales."""

    def _set_capacity(self, quantity, variable_items=()):
        policy = frappe.get_all("Ledger Policy", {"organization": self.org}, pluck="name")[0]
        doc = frappe.get_doc("Ledger Policy", policy)
        if quantity:
            doc.append("normal_capacity", {"item_category": self.group, "quantity": quantity})
        for item in variable_items:
            doc.append("overhead_items", {"income_expense_item": item, "cost_kind": "variable"})
        doc.flags.ignore_links = True  # the subconto values of the scenario are plain codes
        doc.save(ignore_permissions=True)

    def _month_with_output(self, overhead=300, produced=10):
        self._overhead(overhead)
        production = _sub("dr", "23", item_category=self.group, income_expense_item=self.item, department=self.department)
        self._entry("23", "201", 1000, production)
        product = {"item": self.product, "warehouse": self.warehouse}
        self._entry("26", "23", 1000, _sub("dr", "26", **product), _sub("cr", "23", item_category=self.group), qty_dr=produced)

    def test_output_below_normal_leaves_the_unallocated_fixed_overhead_in_the_cost_of_sales(self):
        """AC1, AC2: output 10 of the normal 40 — a quarter of the fixed 91 goes to 23, the rest Дт 901 Кт 91."""
        self._set_capacity(40)
        self._month_with_output()

        step_k3.run_k3(self.closing)

        entries = self._own("К3")
        self.assertEqual(entries.get(("23", "91")), Decimal("75"), entries)
        self.assertEqual(entries.get(("901", "91")), Decimal("225"), entries)
        self.assertEqual(self._balances(lambda code: code in ("91", "23")), {})

    def test_variable_overhead_is_allocated_by_the_fact(self):
        """AC1: an item marked variable is allocated in full whatever the output against the normal capacity."""
        self._set_capacity(40, variable_items=[self.item])
        self._month_with_output()

        entries, _messages = step_k3.build_entries(self.closing)

        self.assertEqual([(e["account_dr"], e["account_cr"], e["amount"]) for e in entries if e["account_cr"] == "91"], [("23", "91", Decimal("300"))])

    def test_output_at_or_above_normal_allocates_everything(self):
        self._set_capacity(10)
        self._month_with_output(produced=12)
        entries, _messages = step_k3.build_entries(self.closing)
        self.assertEqual([(e["account_dr"], e["account_cr"], e["amount"]) for e in entries if e["account_cr"] == "91"], [("23", "91", Decimal("300"))])

    def test_without_normal_capacity_the_result_is_the_same_as_before(self):
        """AC3: no normal capacity in the policy — the whole 91 goes to 23 as before the change."""
        self._month_with_output()
        before = step_k3.build_entries(self.closing)

        self._set_capacity(0, variable_items=[self.item])
        after = step_k3.build_entries(self.closing)

        self.assertEqual(before, after)
        self.assertEqual(
            [(e["account_dr"], e["account_cr"], e["amount"]) for e in after[0] if e["account_cr"] == "91"],
            [("23", "91", Decimal("300"))],
        )
