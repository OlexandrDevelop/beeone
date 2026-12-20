"""T-3036: the expanded balance of the ОСВ over a group of accounts (docs/бухоблік/звіт-осв.md § Розгорнуте сальдо).

НП(С)БО 1 п. 6.1 (розгорнуте відображення розрахунків: дебіторська й кредиторська заборгованість не згортаються);
Інструкція №291 (субрахунки 361/362, 641). The group row is the Σ over the values of the first subconto across ALL its subaccounts.
Real PostgreSQL register facts; no mocks.
"""

import frappe
from frappe.beeone.registers.record_set import RecordSet, register_write

from beeone_app.ledger.report.balance_sheet_f1 import balance_sheet_f1 as f1
from beeone_app.ledger.report.ledger_trial_balance import ledger_trial_balance as osv
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.factories.ledger import make_ledger_policy, make_tax_kind


class TestOsvExpandedGroups(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        make_ledger_policy(organization=self.org)

    def entry(self, dr, cr, amount, **kw):
        name = "T3036-" + frappe.generate_hash()
        with register_write():
            RecordSet("Ledger Entry", "Ledger Operation", name).replace([dict(
                account_dr=dr, account_cr=cr, amount=amount, organization=self.org, posting_date="2026-03-15", **kw)])

    def rows(self, expanded=1, **extra):
        args = frappe._dict(osv.defaults())
        args.update(date_from="2026-03-01", date_to="2026-03-31", organizations=[self.org], expanded_balance=expanded, **extra)
        data = osv.data(args)
        return {r["account_code"]: r for r in data if r.get("account_code")}, [r for r in data if r.get("is_total")][0]

    def test_group_36_keeps_the_receivable_of_361_and_the_advance_of_362(self):
        """A owes 1 000 on 361, the foreign B paid an advance 1 000 on 362: the row 36 is Дт 1 000 / Кт 1 000, not 0 / 0."""
        a, b = make_counterparty(is_customer=1).name, make_counterparty(is_customer=1).name
        self.entry("361", "301", 1000, subconto_dr_1=a)
        self.entry("301", "362", 1000, subconto_cr_1=b)
        rows, total = self.rows()
        self.assertEqual((rows["361"]["closing_dr"], rows["361"]["closing_cr"]), (1000, 0))
        self.assertEqual((rows["362"]["closing_dr"], rows["362"]["closing_cr"]), (0, 1000))
        self.assertEqual((rows["36"]["closing_dr"], rows["36"]["closing_cr"]), (1000, 1000))
        self.assertEqual((rows["36"]["turnover_dr"], rows["36"]["turnover_cr"]), (1000, 1000))
        self.assertEqual((total["closing_dr"], total["closing_cr"]), (1000, 1000))
        # the collapsed balance nets the group: 0 / 0
        collapsed, _total = self.rows(expanded=0)
        self.assertNotIn("36", {c for c, r in collapsed.items() if r["closing_dr"] or r["closing_cr"]})
        # AC2: the asset total of the ОСВ equals the line 1300 of the balance (Ф1): the receivable 1 000
        _cols, f1_rows = f1.execute(frappe._dict(organization=self.org, report_date="2026-03-31", unit="грн"))[:2]
        lines = {r["line_code"]: r["closing"] for r in f1_rows if r.get("line_code")}
        self.assertEqual(float(lines["1300"]), total["closing_dr"])

    def test_same_counterparty_on_361_and_362_is_netted_inside_the_group(self):
        """The same A: Дт 361 1 000 and Кт 362 400 → the group is netted by the value of the subconto: Дт 600 / Кт 0."""
        a = make_counterparty(is_customer=1).name
        self.entry("361", "301", 1000, subconto_dr_1=a)
        self.entry("301", "362", 400, subconto_cr_1=a)
        rows, _total = self.rows()
        self.assertEqual((rows["36"]["closing_dr"], rows["36"]["closing_cr"]), (600, 0))

    def test_group_641_does_not_net_vat_against_profit_tax(self):
        """6412 Кт 50 000, 6413 Дт 20 000 (ПКУ ст. 14, різні податки): the row 641 is Дт 20 000 / Кт 50 000, not Кт 30 000."""
        vat, profit = make_tax_kind(account="6412").name, make_tax_kind(account="6413").name
        self.entry("301", "6412", 50000, subconto_cr_1=vat)
        self.entry("6413", "301", 20000, subconto_dr_1=profit)
        rows, total = self.rows()
        self.assertEqual((rows["6412"]["closing_dr"], rows["6412"]["closing_cr"]), (0, 50000))
        self.assertEqual((rows["6413"]["closing_dr"], rows["6413"]["closing_cr"]), (20000, 0))
        self.assertEqual((rows["641"]["closing_dr"], rows["641"]["closing_cr"]), (20000, 50000))
        self.assertEqual((rows["64"]["closing_dr"], rows["64"]["closing_cr"]), (20000, 50000))
        self.assertEqual((total["closing_dr"], total["closing_cr"]), (50000, 50000))
        collapsed, _total = self.rows(expanded=0)
        self.assertEqual((collapsed["641"]["closing_dr"], collapsed["641"]["closing_cr"]), (0, 30000))

    def f1_line(self, code):
        _cols, f1_rows = f1.execute(frappe._dict(organization=self.org, report_date="2026-03-31", unit="грн"))[:2]
        return float({r["line_code"]: r["closing"] for r in f1_rows if r.get("line_code")}[code])

    def test_group_37_keeps_the_advance_371_and_the_debt_377(self):
        """371 Дт 1 000 (виданий аванс) and 377 Кт 1 000 (борг іншому): the row 37 is Дт 1 000 / Кт 1 000, not 0 / 0."""
        a = make_counterparty(is_supplier=1).name
        self.entry("371", "301", 1000, subconto_dr_1=a)
        self.entry("301", "377", 1000, subconto_cr_1=a)
        rows, total = self.rows()
        self.assertEqual((rows["37"]["closing_dr"], rows["37"]["closing_cr"]), (1000, 1000))
        self.assertEqual((total["closing_dr"], total["closing_cr"]), (1000, 1000))

    def test_group_68_keeps_the_advance_681_and_the_debt_685(self):
        """681 Кт 1 000 (аванс одержаний) and 685 Дт 1 000: the row 68 is Дт 1 000 / Кт 1 000."""
        a = make_counterparty(is_customer=1).name
        self.entry("301", "681", 1000, subconto_cr_1=a)
        self.entry("685", "301", 1000, subconto_dr_1=a)
        rows, total = self.rows()
        self.assertEqual((rows["68"]["closing_dr"], rows["68"]["closing_cr"]), (1000, 1000))
        self.assertEqual((total["closing_dr"], total["closing_cr"]), (1000, 1000))

    def test_group_64_keeps_vat_641_and_unconfirmed_credit_6442(self):
        """6412 Кт 50 000 and 6442 Дт 10 000: the row 64 is Дт 10 000 / Кт 50 000; the total Дт 50 000 (cash 40 000 + 10 000) equals Ф1 1300."""
        vat = make_tax_kind(account="6412").name
        a = make_counterparty(is_supplier=1).name
        self.entry("301", "6412", 50000, subconto_cr_1=vat)
        self.entry("6442", "301", 10000, subconto_dr_1=a)
        rows, total = self.rows()
        self.assertEqual((rows["64"]["closing_dr"], rows["64"]["closing_cr"]), (10000, 50000))
        self.assertEqual((total["closing_dr"], total["closing_cr"]), (50000, 50000))
        self.assertEqual(self.f1_line("1300"), total["closing_dr"])
