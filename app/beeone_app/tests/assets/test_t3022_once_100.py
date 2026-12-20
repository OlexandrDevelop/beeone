# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3022: «100 % при введенні» (МНМА) — one source of the method, the disposal in the month of the commissioning, the
liquidation value of ПОМ-4, the tax difference in the period of the expense.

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


class TestOnce100(BeeOneTestCase):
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

    # ------------------------------------------------------------ AC1: one source of the method

    def test_card_straight_line_row_once_100_is_not_doubled(self):
        asset, acquisition = self._accept("straight_line", "once_100")
        self.assertEqual([e[3] for e in _entries(acquisition) if e[0] == "ПОМ-4"], [12000])
        self.assertEqual(_account_balance(self.org, WEAR, asset), -12000)
        self._accrue("2026-02-01", "2026-03-01")
        # НА-1 reads the same parameters (once_100): no second 12 000 in 132
        self.assertEqual(_account_balance(self.org, WEAR, asset), -12000)

    def test_card_once_100_row_50_50_is_not_skipped(self):
        asset, acquisition = self._accept("once_100", "once_50_50")
        self.assertEqual([e for e in _entries(acquisition) if e[0] == "ПОМ-4"], [])
        self._accrue("2026-01-01", "2026-02-01")
        # the first half (6 000) by НА-1 in the month of the commissioning, the second half is written by the disposal
        self.assertEqual(_account_balance(self.org, WEAR, asset), -6000)
        disposal = self._disposal(asset, "2026-03-20")
        disposal.submit()
        entries = _entries(disposal)
        self.assertIn(("СМ-1", "1321", "1121", Decimal(12000)), entries)
        self.assertEqual(_account_balance(self.org, WEAR, asset), 0)

    # ------------------------------------------------------------ AC2, AC3: disposal in the month, liquidation value

    def test_disposal_in_the_month_of_the_commissioning(self):
        asset, acquisition = self._accept("once_100", "once_100", liquidation=1000)
        # AC3: the register's room is cost − liquidation (calculate_amount: R − L)
        self.assertEqual([e[3] for e in _entries(acquisition) if e[0] == "ПОМ-4"], [11000])
        self.assertEqual(_account_balance(self.org, WEAR, asset), -11000)
        disposal = self._disposal(asset, "2026-01-20")
        row = disposal.assets[0]
        self.assertEqual([Decimal(str(row.get(f))) for f in ("cost", "depreciation_before", "final_depreciation", "residual_value")],
            [12000, 0, 11000, 1000])
        disposal.submit()
        entries = _entries(disposal)
        self.assertIn(("СМ-1", "1321", "1121", Decimal(11000)), entries)
        self.assertIn(("СМ-2", "976", "1121", Decimal(1000)), entries)
        self.assertNotIn("СМ-6", [e[0] for e in entries])
        self.assertEqual(_account_balance(self.org, WEAR, asset), 0)
        self.assertEqual(_account_balance(self.org, "112", asset), 0)
        disposal.cancel()
        self.assertEqual(_account_balance(self.org, WEAR, asset), -11000)
        self.assertEqual(_account_balance(self.org, "112", asset), 12000)

    # ------------------------------------------------------------ AC4: the tax difference in the period of the expense

    def test_december_commissioning_is_the_expense_of_december(self):
        from beeone_app.ledger import tax_differences as td

        asset, _acquisition = self._accept("once_100", "once_100", date="2026-12-10")
        with patch("beeone_app.assets.doctype.depreciation.depreciation.nowdate", return_value="2027-02-01"):
            self._accrue("2027-01-01")
        td._CACHE.clear()
        year = td._amortization_by_asset(self.org, "2026-01-01", "2026-12-31")[asset]
        self.assertEqual((year["book_amount"], year["tax_amount"]), (12000, 12000))
        td._CACHE.clear()
        self.assertNotIn(asset, td._amortization_by_asset(self.org, "2027-01-01", "2027-12-31"))
