# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3043: modernization of «100 % при введенні» (МНМА) is expensed in its month (МД-2), НП(С)БО 7 п. 26-27.

Source of truth: docs/майно/прийняття-до-обліку.md, docs/майно/нарахування-амортизації.md, docs/майно/списання-майна.md;
НП(С)БО 7 п. 19, 22, 26 (the method and the liquidation value), Інструкція №291 (132 «Знос інших необоротних матеріальних
активів»), ПКУ ст. 138.3.3. The asset: low-value tool, cost 12 000, accepted on 10.01.2026 (or 10.12.2026).
"""

from decimal import Decimal
from unittest.mock import patch

import frappe

from beeone_app.tests.assets.test_t2816_disposal import _entries
from beeone_app.tests.base import BeeOneTestCase

WEAR = "132"


def _account_balance(organization, account, asset) -> Decimal:
    """Дт − Кт of the account (and its sub-accounts, 132 → 1321) by the asset (the subconto «Майно»)."""
    total = Decimal(0)
    for side, sign in (("dr", 1), ("cr", -1)):
        value = frappe.db.sql(
            f"""select coalesce(sum(amount), 0) from "tabLedger Entry"
            where organization = %s and account_{side} like %s and subconto_{side}_1 = %s""",
            (organization, account + "%", asset),
        )[0][0]
        total += sign * Decimal(str(value))
    return total


class TestOnce100Modernization(BeeOneTestCase):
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
        make_ledger_policy(organization=self.org, period="2027-01-01")
        self.department = make_business_unit(unit_type="department").name
        self.line = make_business_line().name
        self.depreciation_item = make_income_expense_item().name
        self.expense = make_income_expense_item().name

    def _accept(self, card, row, date="2026-01-10", liquidation=0):
        from beeone_app.assets.doctype.asset_modernization.asset_modernization import investment_account
        from beeone_app.tests.factories.assets import make_fixed_asset
        from beeone_app.tests.factories.ledger import make_ledger_operation

        asset = make_fixed_asset(asset_group="low_value", depreciation_method=card, useful_life_months=12).name
        make_ledger_operation(
            organization=self.org, posting_date=date,
            entries=[{"account_dr": investment_account(asset) + "1", "subconto_dr_kind_1": "fixed_asset",
                "subconto_dr_doctype_1": "Fixed Asset", "subconto_dr_1": asset, "account_cr": "401", "amount": 12000}],
        ).submit()
        acquisition = frappe.get_doc({"doctype": "Asset Acquisition", "organization": self.org, "operation_kind": "from_investments",
            "posting_date": date, "posting_time": "10:00:00", "department": self.department, "assets": [{
                "asset": asset, "cost": 12000, "commissioning_date": date, "depreciation_method": row,
                "useful_life_months": 12, "liquidation_value": liquidation,
                "income_expense_item": self.depreciation_item, "business_line": self.line}]}
        ).insert(ignore_permissions=True)
        acquisition.submit()
        return asset, acquisition

    def _accrue(self, *months):
        from beeone_app.finance.month_closing import step_depreciation

        for month in months:
            outcome = step_depreciation.run_depreciation(frappe._dict(organization=self.org, period_month=month))
            self.assertEqual(outcome.state, "done", (month, outcome.messages))

    def _disposal(self, asset, date):
        return frappe.get_doc({"doctype": "Asset Disposal", "organization": self.org, "operation_kind": "write_off",
            "posting_date": date, "posting_time": "12:00:00", "reason": "Вибуття", "income_expense_item": self.expense,
            "business_line": self.line, "assets": [{"asset": asset}]}).insert(ignore_permissions=True)

    def _modernize(self, asset, amount, date):
        from beeone_app.assets.doctype.asset_modernization.asset_modernization import investment_account
        from beeone_app.tests.factories.ledger import make_ledger_operation

        make_ledger_operation(
            organization=self.org, posting_date=date,
            entries=[{"account_dr": investment_account(asset) + "1", "subconto_dr_kind_1": "fixed_asset",
                "subconto_dr_doctype_1": "Fixed Asset", "subconto_dr_1": asset, "account_cr": "401", "amount": amount}],
        ).submit()
        doc = frappe.get_doc({"doctype": "Asset Modernization", "organization": self.org, "asset": asset, "amount": amount,
            "posting_date": date, "posting_time": "11:00:00"}).insert(ignore_permissions=True)
        doc.submit()
        return doc

    def test_modernization_is_expensed_and_disposal_clears_132(self):
        """Cost 12 000 (ПОМ-4 12 000), +3 000 modernization on 15.02.2026: МД-2 Дт expense Кт 132 3 000; НА-1 of the next
        months does not double it; the disposal (СМ-1 15 000) leaves 132 and 112 at zero."""
        asset, _acquisition = self._accept("once_100", "once_100")
        self.assertEqual(_account_balance(self.org, WEAR, asset), -12000)
        modernization = self._modernize(asset, 3000, "2026-02-15")
        entries = _entries(modernization)
        self.assertIn(("МД-1", "1121", "1531", Decimal(3000)), entries)
        md2 = [e for e in entries if e[0] == "МД-2"]
        self.assertEqual([(e[0], e[2], e[3]) for e in md2], [("МД-2", "1321", Decimal(3000))])
        self.assertRegex(md2[0][1], r"^(23|91|92|93)")
        self.assertEqual(_account_balance(self.org, WEAR, asset), -15000)
        self._accrue("2026-02-01", "2026-03-01")
        self.assertEqual(_account_balance(self.org, WEAR, asset), -15000)
        disposal = self._disposal(asset, "2026-04-20")
        row = disposal.assets[0]
        self.assertEqual([Decimal(str(row.get(f))) for f in ("cost", "depreciation_before", "final_depreciation", "residual_value")],
            [15000, 15000, 0, 0])
        disposal.submit()
        self.assertIn(("СМ-1", "1321", "1121", Decimal(15000)), _entries(disposal))
        self.assertEqual(_account_balance(self.org, WEAR, asset), 0)
        self.assertEqual(_account_balance(self.org, "112", asset), 0)
        disposal.cancel()
        self.assertEqual(_account_balance(self.org, WEAR, asset), -15000)

    def test_cancelled_modernization_reverses_the_expense(self):
        asset, _acquisition = self._accept("once_100", "once_100")
        modernization = self._modernize(asset, 3000, "2026-02-15")
        self.assertEqual(_account_balance(self.org, WEAR, asset), -15000)
        modernization.cancel()
        self.assertEqual(_account_balance(self.org, WEAR, asset), -12000)

    def test_disposal_right_after_modernization_before_accrual(self):
        """Disposal in the month of the modernization (register wear still 12 000): «Дознос» takes the 3 000, no СМ-6, 132 = 0."""
        asset, _acquisition = self._accept("once_100", "once_100")
        self._modernize(asset, 3000, "2026-02-15")
        disposal = self._disposal(asset, "2026-02-20")
        disposal.submit()
        self.assertIn(("СМ-1", "1321", "1121", Decimal(15000)), _entries(disposal))
        self.assertEqual(_account_balance(self.org, WEAR, asset), 0)

    def test_modernization_of_straight_line_asset_is_not_expensed(self):
        asset, _acquisition = self._accept("straight_line", "straight_line")
        modernization = self._modernize(asset, 3000, "2026-02-15")
        self.assertNotIn("МД-2", [e[0] for e in _entries(modernization)])
