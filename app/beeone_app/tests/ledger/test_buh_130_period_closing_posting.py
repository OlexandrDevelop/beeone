# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ledger Period Closing posting (docs/бухоблік/закриття-періоду.md, К0…К5, «Рухи по регістрах»): the steps write the
entries of the ledger for the closing document, the cancel deletes them.

Scenario: a sale of one piece for 100 on 15 June (estimate of the cost 40), a later receipt of 10 pieces for 800 on 20 June;
the management closing of June corrects the cost of the shipment to 60 (average of the month) and is posted first
(К0 needs it, К1 reads its cost adjustments); then the ledger closing of June is posted.
"""

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.closing import ensure_closing_data, MONTH, make_june_sale, make_month_closing_doc

REGISTRAR = "Ledger Period Closing"


def _entries(closing, **filters):
    return frappe.get_all(
        "Ledger Entry",
        {"registrar_type": REGISTRAR, "registrar": closing.name, **filters},
        ["account_dr", "account_cr", "amount", "rule_code", "content"],
        order_by="line_no",
    )


class TestLedgerPeriodClosingPosting(HiveFirmTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # the predefined data is created once and kept: it is idempotent and costs seconds on a cold site
        from beeone_app.ledger.closing.runner import ensure_sequence

        ensure_closing_data()
        # the Sequence of the closing exists on a migrated site; a rolled-back test must not leave only its cache behind
        ensure_sequence()
        frappe.db.commit()
        # a throw-away run loads the metadata and the code once, so that no single test carries the cost of a cold site
        make_month_closing_doc(make_june_sale(ledger=True).organization).submit()
        frappe.db.rollback()

    def _posted_month(self):
        shipment = make_june_sale(ledger=True, late_receipt=True)
        make_month_closing_doc(shipment.organization).submit()
        closing = frappe.get_doc({"doctype": REGISTRAR, "organization": shipment.organization, "period": MONTH})
        closing.insert(ignore_permissions=True)
        closing.submit()
        closing.reload()
        return shipment, closing

    def test_every_step_runs_and_writes_its_entries(self):
        _shipment, closing = self._posted_month()
        states = {row.step: row.state for row in closing.steps}
        self.assertNotIn("error", states.values(), {row.step: row.message for row in closing.steps})
        self.assertEqual({row.rule_code for row in _entries(closing)} - {"К5"}, {"К1", "К4"})
        for row in closing.steps:
            if row.step in ("cost_adjustment", "close_income_expense"):
                self.assertGreater(row.entries_count, 0, row.step)

    def test_cost_adjustment_entry_is_the_difference_of_the_management_closing(self):
        shipment, closing = self._posted_month()
        # the adjustments of this organization only: the site may hold the closings of other tests
        adjustment = frappe.db.sql(
            """select coalesce(sum(abs(amount)), 0) from `tabStock` where registrar_type = 'Month Closing' and qty = 0
            and organization = %s""",
            shipment.organization,
        )[0][0]
        self.assertEqual(adjustment, 20)
        self.assertEqual(sum(abs(row.amount) for row in _entries(closing, rule_code="К1")), 20)

    def test_cancel_deletes_the_entries_and_resets_the_steps(self):
        _shipment, closing = self._posted_month()
        self.assertTrue(_entries(closing))
        closing.cancel()
        self.assertEqual(_entries(closing), [])
        closing.reload()
        self.assertTrue(all(row.state in ("pending", "skipped") for row in closing.steps))
