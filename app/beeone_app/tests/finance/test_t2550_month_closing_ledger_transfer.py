# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2550: «Передати в бухоблік» of the Month Closing (docs/фінанси/закриття-місяця.md, `transfer_to_ledger`).

The flag is on by default when the organization keeps the regulated ledger in the month, and cannot be on when it does not.
Posting the closing with the flag creates and posts «Закриття періоду (бухоблік)» of the same month (its К1 takes the
cost correction of the management closing); reposting reposts the same one; the cancel cancels it.
"""

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.closing import MONTH, ensure_closing_data, make_june_sale

LEDGER_CLOSING = "Ledger Period Closing"


def _month_closing(organization, **values):
    return frappe.get_doc({"doctype": "Month Closing", "organization": organization, "period_month": MONTH, **values}).insert(
        ignore_permissions=True
    )


def _ledger_closings(organization):
    return frappe.get_all(LEDGER_CLOSING, {"organization": organization, "period": MONTH}, ["name", "docstatus"])


class TestMonthClosingLedgerTransfer(HiveFirmTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from beeone_app.ledger.closing.runner import ensure_sequence

        ensure_closing_data()
        ensure_sequence()
        frappe.db.commit()

    def test_flag_follows_the_ledger_of_the_organization(self):
        from beeone_app.core import forms

        with_ledger = make_june_sale(ledger=True).organization
        without = make_june_sale().organization
        handlers = forms.registry.get_on_create("Month Closing")
        self.assertTrue(handlers)
        for organization, expected in ((with_ledger, 1), (without, 0)):
            doc = frappe.new_doc("Month Closing")
            doc.update({"organization": organization, "period_month": MONTH})
            for handler in handlers:
                handler(doc)
            self.assertEqual(doc.transfer_to_ledger, expected, organization)
            # the change of the organization recomputes it (the form handler of the field)
            for handler in forms.registry.get_on_change("Month Closing", "organization"):
                handler(doc)
            self.assertEqual(doc.transfer_to_ledger, expected, organization)

    def test_flag_is_refused_without_the_ledger(self):
        organization = make_june_sale().organization
        with self.assertRaises(frappe.ValidationError) as caught:
            _month_closing(organization, transfer_to_ledger=1)
        self.assertIn("Бухоблік не ведеться: передача неможлива", str(caught.exception))

    def test_posting_passes_the_month_to_the_ledger_and_the_cancel_takes_it_back(self):
        organization = make_june_sale(ledger=True, late_receipt=True).organization
        closing = _month_closing(organization, transfer_to_ledger=1)
        closing.submit()
        closing.reload()
        self.assertEqual(closing.closing_state, "closed", [(r.step, r.step_state, r.message) for r in closing.steps])
        self.assertTrue(closing.ledger_closing)
        ledger = frappe.get_doc(LEDGER_CLOSING, closing.ledger_closing)
        self.assertEqual((ledger.docstatus, ledger.organization, str(ledger.period)), (1, organization, MONTH))
        self.assertNotIn("error", {row.state for row in ledger.steps}, {row.step: row.message for row in ledger.steps})
        # К1 took the cost correction of the management closing (the cost 40 → 60 of the shipment)
        rules = set(
            frappe.get_all("Ledger Entry", {"registrar_type": LEDGER_CLOSING, "registrar": ledger.name}, pluck="rule_code")
        )
        self.assertIn("К1", rules)

        # reposting the management closing reposts the same ledger closing, it does not make a second one
        closing.repost()
        self.assertEqual([row.docstatus for row in _ledger_closings(organization)], [1])

        closing.reload()
        closing.cancel()
        # the 1C model: the cancel ends in a draft
        self.assertEqual(frappe.db.get_value(LEDGER_CLOSING, ledger.name, "docstatus"), 0)

    def test_without_the_flag_nothing_is_passed(self):
        organization = make_june_sale(ledger=True).organization
        closing = _month_closing(organization, transfer_to_ledger=0)
        closing.submit()
        closing.reload()
        self.assertEqual(closing.closing_state, "closed")
        self.assertFalse(closing.ledger_closing)
        self.assertEqual(_ledger_closings(organization), [])
