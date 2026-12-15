# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Перевірка заборгованості» of the page «Податки» (2026-12-15): by the register of BeeOne, free and without a КЕП."""

from datetime import date
from unittest.mock import patch

from beeone_app.tax_reporting import fop_receipt, fop_taxes
from beeone_app.tests.base import BeeOneTestCase


def row(kind, amount, paid, deadline, period="2026-07-01"):
    return {"charge_kind": kind, "amount": amount, "paid": paid, "due": max(amount - paid, 0), "deadline": deadline,
            "tax_period": period, "period_label": "III кв. 2026", "rate": 5}


class TestDebtCheck(BeeOneTestCase):
    def check(self, rows):
        with patch.object(fop_receipt, "check_access"), patch.object(fop_receipt, "_organization", return_value="ORG"), \
                patch.object(fop_taxes, "obligations", return_value=rows), \
                patch.object(fop_receipt, "_first_year", return_value=2026):
            return fop_receipt.debt_check(on=date(2026, 12, 15))

    def test_overdue_is_debt_and_future_is_to_pay(self):
        data = self.check([row("single_tax", 1000, 400, date(2026, 11, 19)), row("ssc_self", 500, 0, date(2027, 1, 19))])
        year = data["years"][0]
        taxes = {t["charge_kind"]: t for t in year["taxes"]}
        self.assertEqual(600, taxes["single_tax"]["debt"])
        self.assertEqual("2026-11-19", taxes["single_tax"]["overdue_since"])
        self.assertEqual(0, taxes["ssc_self"]["debt"])
        self.assertEqual(500, taxes["ssc_self"]["to_pay"])
        self.assertEqual(600, data["debt"])

    def test_overpaid(self):
        data = self.check([row("military_levy", 100, 150, date(2026, 11, 19))])
        self.assertEqual(0, data["debt"])
        self.assertEqual(50, data["overpaid"])
