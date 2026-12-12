# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2816: the disposal of a fixed asset in the ledger — acceptance → 3 months of depreciation → sale / liquidation /
shortage, and the closing of the month of the disposal.

Source of truth: docs/майно/списання-майна.md (the rows from the register on the date, the checks, «Дознос при вибутті»
А2), docs/майно/нарахування-амортизації.md (А1: the month of the disposal is accrued once — by the disposal),
docs/бухоблік/проводки-документів.md (СМ-1…СМ-7). The asset: cost 12 000, straight line 12 months, accepted on
15.01.2026; the accruals of February, March and April are 1 000 each, the disposal of 20.05.2026 adds May (1 000).
"""

from decimal import Decimal

import frappe

from beeone_app.tests.base import BeeOneTestCase

ACCEPTED = "2026-01-15"
DISPOSED = "2026-05-20"
MAY = "2026-05-01"


def _entries(doc) -> list[tuple]:
    rows = frappe.get_all(
        "Ledger Entry",
        filters={"registrar_type": doc.doctype, "registrar": doc.name},
        fields=["account_dr", "account_cr", "amount", "rule_code"],
        order_by="line_no asc, name asc",
        limit=0,
    )
    return [(r.rule_code, r.account_dr, r.account_cr, Decimal(str(r.amount))) for r in rows if r.account_cr]


def _account_balance(organization, account, asset) -> Decimal:
    """Дт − Кт of the account by the asset (the subconto «Майно») over all the entries."""
    total = Decimal(0)
    for side, sign in (("dr", 1), ("cr", -1)):
        value = frappe.db.sql(
            f"""select coalesce(sum(amount), 0) from "tabLedger Entry"
            where organization = %s and account_{side} = %s and subconto_{side}_1 = %s""",
            (organization, account, asset),
        )[0][0]
        total += sign * Decimal(str(value))
    return total


class TestAssetDisposalScenario(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.ledger.resolver import clear_account_cache
        from beeone_app.tests.factories.closing import ensure_closing_data
        from beeone_app.tests.factories.company import make_accounting_policy, make_business_unit, make_currency, make_organization
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.ledger import make_ledger_policy

        clear_account_cache()
        ensure_closing_data()
        if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_currency", make_currency("UAH").name)
        frappe.db.set_single_value("BeeOne Settings", "accounting_start_date", "2026-01-01")
        frappe.db.set_single_value("BeeOne Settings", "use_fixed_assets", 1)
        clear_settings_cache()
        self.org = make_organization().name
        make_accounting_policy(organization=self.org)
        make_ledger_policy(organization=self.org, period="2026-01-01")
        self.department = make_business_unit(unit_type="department").name
        self.line = make_business_line().name
        self.depreciation_item = make_income_expense_item().name
        self.expense = make_income_expense_item().name

    # ------------------------------------------------------------ the scenario

    def _accept(self, method="straight_line", **values):
        from beeone_app.tests.factories.assets import make_fixed_asset

        group = "low_value" if method == "once_50_50" else "machinery"
        asset = make_fixed_asset(asset_group=group, depreciation_method=method, useful_life_months=12).name
        self._invest(asset, 12000)
        row = {"asset": asset, "cost": 12000, "commissioning_date": ACCEPTED, "depreciation_method": method,
            "useful_life_months": 12, "liquidation_value": 0, "income_expense_item": self.depreciation_item,
            "business_line": self.line, **values}
        frappe.get_doc({"doctype": "Asset Acquisition", "organization": self.org, "operation_kind": "from_investments",
            "posting_date": ACCEPTED, "posting_time": "10:00:00", "department": self.department, "assets": [row]}
        ).insert(ignore_permissions=True).submit()
        return asset

    def _invest(self, asset, amount):
        """T-2827: the cost of the acceptance «З капітальних інвестицій» agrees with the debit balance of 152 / 153 / 154."""
        from beeone_app.assets.doctype.asset_modernization.asset_modernization import investment_account
        from beeone_app.tests.factories.ledger import make_ledger_operation

        make_ledger_operation(
            organization=self.org, posting_date="2026-01-10",
            entries=[{"account_dr": investment_account(asset) + "1", "subconto_dr_kind_1": "fixed_asset",
                "subconto_dr_doctype_1": "Fixed Asset", "subconto_dr_1": asset, "account_cr": "401", "amount": amount}],
        ).submit()

    def _accrue(self, *months):
        from beeone_app.finance.month_closing import step_depreciation

        for month in months:
            outcome = step_depreciation.run_depreciation(frappe._dict(organization=self.org, period_month=month))
            self.assertEqual(outcome.state, "done", (month, outcome.messages))

    def _disposal(self, kind="write_off", date=DISPOSED, time="12:00:00", **values):
        return frappe.get_doc({"doctype": "Asset Disposal", "organization": self.org, "operation_kind": kind,
            "posting_date": date, "posting_time": time, "reason": "Вибуття", "income_expense_item": self.expense,
            "business_line": self.line, "assets": [{"asset": values.pop("asset")}], **values}).insert(ignore_permissions=True)

    def _row(self, doc):
        row = doc.assets[0]
        return tuple(Decimal(str(row.get(f))) for f in ("cost", "depreciation_before", "final_depreciation", "residual_value"))

    def _three_months(self, method="straight_line", **values):
        asset = self._accept(method, **values)
        # «50 % + 50 %»: the first half falls in the month of the commissioning (T-2827)
        self._accrue(*(("2026-01-01",) if method == "once_50_50" else ()), "2026-02-01", "2026-03-01", "2026-04-01")
        return asset

    def assertClosed(self, asset):
        """The asset left the register and the ledger: 104 and 131 by the asset are zero."""
        balance = frappe.db.sql(
            """select coalesce(sum(cost), 0), coalesce(sum(depreciation), 0), coalesce(sum(qty), 0)
            from "tabAsset Balance" where organization = %s and asset = %s""", (self.org, asset))[0]
        self.assertEqual([Decimal(str(v)) for v in balance], [0, 0, 0])
        self.assertEqual(_account_balance(self.org, "104", asset), 0)
        self.assertEqual(_account_balance(self.org, "131", asset), 0)

    # ------------------------------------------------------------ AC1, AC3: liquidation, the month of the disposal

    def test_liquidation_fills_the_rows_and_posts_the_wear_and_the_residual(self):
        asset = self._three_months()
        doc = self._disposal(asset=asset)
        # 3 × 1 000 accrued, May (the month of the disposal) is the «Дознос при вибутті»
        self.assertEqual(self._row(doc), (12000, 3000, 1000, 8000))
        self.assertEqual(doc.assets[0].department, self.department)
        doc.submit()
        entries = _entries(doc)
        self.assertIn(("СМ-1", "131", "104", Decimal(4000)), entries)
        self.assertIn(("СМ-2", "976", "104", Decimal(8000)), entries)
        final = [e for e in entries if e[0] == "СМ-6"]
        self.assertEqual(len(final), 1)
        self.assertEqual((final[0][2], final[0][3]), ("131", Decimal(1000)))
        self.assertFalse(final[0][1].startswith("97"), final[0])
        self.assertClosed(asset)
        self.assertEqual(frappe.db.get_value("Fixed Asset", asset, "asset_state"), "disposed")

    def test_the_month_of_the_disposal_is_accrued_once_and_the_closing_passes(self):
        from beeone_app.tests.factories.closing import make_month_closing_doc

        asset = self._three_months()
        self._disposal(asset=asset).submit()
        closing = make_month_closing_doc(self.org, period_month=MAY, lock_after=0)
        closing.submit()
        closing.reload()
        self.assertEqual(closing.closing_state, "closed", [(r.step, r.step_state, r.message) for r in closing.steps])
        may = frappe.db.get_value("Depreciation", {"organization": self.org, "period_month": MAY, "docstatus": 1}, "name")
        self.assertTrue(may)
        self.assertNotIn(asset, [r.asset for r in frappe.get_doc("Depreciation", may).assets])
        accrued = frappe.db.sql(
            """select coalesce(sum(depreciation), 0) from "tabAsset Balance"
            where organization = %s and asset = %s and direction = 'receipt'""", (self.org, asset))[0][0]
        self.assertEqual(Decimal(str(accrued)), 4000)
        self.assertClosed(asset)

    def test_an_accrual_of_the_month_before_the_disposal_is_not_repeated(self):
        """The accrual of May (31.05 23:59:00) is posted before the disposal (31.05 23:59:30): the disposal takes it from
        the register and adds nothing for the month."""
        asset = self._three_months()
        self._accrue(MAY)
        doc = self._disposal(asset=asset, date="2026-05-31", time="23:59:30")
        self.assertEqual(self._row(doc), (12000, 4000, 0, 8000))
        doc.submit()
        self.assertNotIn("СМ-6", [e[0] for e in _entries(doc)])
        self.assertClosed(asset)

    def test_a_depreciation_after_the_date_refuses_the_disposal(self):
        asset = self._three_months()
        doc = self._disposal(asset=asset, date="2026-04-10")
        with self.assertRaisesRegex(frappe.ValidationError, "нараховано амортизацію за пізніший період"):
            doc.submit()

    def test_the_accrual_of_a_disposed_asset_is_refused_and_its_cancel_waits_for_the_disposal(self):
        asset = self._three_months()
        self._disposal(asset=asset).submit()
        april = frappe.get_doc("Depreciation", {"organization": self.org, "period_month": "2026-04-01"})
        with self.assertRaisesRegex(frappe.ValidationError, "Спочатку скасуйте списання майна"):
            april.cancel()
        from beeone_app.assets.doctype.depreciation.depreciation import asset_row

        self.assertIsNone(asset_row(self.org, asset, MAY))

    def test_rows_are_checked(self):
        asset = self._three_months()
        doc = self._disposal(asset=asset)
        doc.assets[0].final_depreciation = 99999
        doc.assets[0].residual_value = -1
        doc.save()  # the read-only columns are calculated again from the register
        self.assertEqual(self._row(doc), (12000, 3000, 1000, 8000))
        doc.append("assets", {"asset": asset})
        with self.assertRaisesRegex(frappe.ValidationError, "вже є в документі"):
            doc.save()

    def test_an_asset_not_in_the_organization_is_refused(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        doc = self._disposal(asset=make_fixed_asset().name)
        self.assertEqual(self._row(doc), (0, 0, 0, 0))
        with self.assertRaisesRegex(frappe.ValidationError, "не числиться в організації"):
            doc.submit()

    # ------------------------------------------------------------ AC3: 50 % + 50 %

    def test_fifty_fifty_writes_the_second_half_to_the_expense_account(self):
        asset = self._three_months("once_50_50")
        doc = self._disposal(asset=asset)
        # the first half in January (the month of the commissioning), nothing for February–May, the second half at the disposal
        self.assertEqual(self._row(doc), (12000, 6000, 6000, 0))
        doc.submit()
        entries = _entries(doc)
        final = [e for e in entries if e[0] == "СМ-6"]
        # a low-value asset: the wear account 132 and the asset account 112 (the group of the methods «100 %» and «50 % + 50 %»)
        self.assertEqual([(e[2], e[3]) for e in final], [("1321", Decimal(6000))])
        self.assertFalse(final[0][1].startswith("97"), final[0])
        self.assertIn(("СМ-1", "1321", "1121", Decimal(12000)), entries)
        self.assertNotIn("СМ-2", [e[0] for e in entries])
        self.assertClosed(asset)

    # ------------------------------------------------------------ AC4: sale, shortage

    def test_sale_goes_through_286_to_943(self):
        asset = self._three_months()
        doc = self._disposal("sale", asset=asset)
        doc.submit()
        entries = _entries(doc)
        self.assertIn(("СМ-3", "286", "104", Decimal(8000)), entries)
        self.assertIn(("СМ-3", "943", "286", Decimal(8000)), entries)
        self.assertNotIn("972", [e[1] for e in entries])
        self.assertEqual(_account_balance(self.org, "286", asset), 0)
        self.assertClosed(asset)

    def test_shortage_to_947_and_the_compensation_375_716(self):
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.payroll import make_individual

        asset = self._three_months()
        culprit = make_individual()
        counterparty = make_counterparty().name
        frappe.db.set_value("Individual", culprit.name, "counterparty", counterparty)
        doc = self._disposal("shortage", asset=asset, culprit=culprit.name, compensation_amount=9000)
        doc.submit()
        entries = _entries(doc)
        self.assertIn(("СМ-2", "947", "104", Decimal(8000)), entries)
        self.assertIn(("СМ-7", "375", "716", Decimal(9000)), entries)
        self.assertNotIn("976", [e[1] for e in entries])
        self.assertClosed(asset)

    def test_the_culprit_needs_the_compensation(self):
        from beeone_app.tests.factories.payroll import make_individual

        asset = self._three_months()
        doc = self._disposal("shortage", asset=asset, culprit=make_individual().name)
        with self.assertRaisesRegex(frappe.ValidationError, "Вкажіть суму відшкодування"):
            doc.submit()

    def test_cancel_returns_the_asset(self):
        asset = self._three_months()
        doc = self._disposal(asset=asset)
        doc.submit()
        doc.cancel()
        self.assertEqual(_entries(doc), [])
        self.assertEqual(frappe.db.get_value("Fixed Asset", asset, "asset_state"), "in_use")
        self.assertEqual(_account_balance(self.org, "104", asset), 12000)
        self.assertEqual(_account_balance(self.org, "131", asset), -3000)


class TestRulesInOnePlace(BeeOneTestCase):
    def test_pom_and_sm_rules_are_registered_once_by_the_ledger_module(self):
        from beeone_app.assets import asset_movements
        from beeone_app.ledger import postings

        self.assertFalse(hasattr(asset_movements, "register_rules"))
        for doctype, codes in (("Asset Acquisition", ("ПОМ-1", "ПОМ-2", "ПОМ-3", "ПОМ-4")),
                ("Asset Disposal", ("СМ-1", "СМ-2", "СМ-3", "СМ-4", "СМ-6", "СМ-7"))):
            rules = [r for r in postings.rules_for(doctype) if r.code in codes]
            self.assertEqual(sorted(r.code for r in rules), sorted(codes), doctype)
            self.assertEqual({r.func.__module__ for r in rules}, {"beeone_app.ledger.postings.assets"}, doctype)
