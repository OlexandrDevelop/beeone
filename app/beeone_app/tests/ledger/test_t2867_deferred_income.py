# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2867: доходи майбутніх періодів (69) і визнання доходу від послуг за ступенем завершеності (П(С)БО 15 п. 5, 10, 11;
docs/бухоблік/доходи-майбутніх-періодів.md, закриття-періоду.md «К1», проводки-документів.md).

AC1: a prepayment for several months — Дт 361 Кт 69, the closing К1 moves the share of every month to 703.
AC2: the revenue of a long contract by the degree of completion; the act does not post the recognized revenue again.
"""

from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.ledger.closing import step_k1
from beeone_app.ledger.postings import services_deferred_income as svc
from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc, posting_case_class

PostingCase = posting_case_class()
CLOSING = "Ledger Period Closing"


class DeferredCase(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.products import make_item

        self.service = make_item(item_type="service", vat_rate=self.vat20).name

    def ledger(self, doc, **extra):
        filters = {"registrar_type": doc.doctype, "registrar": doc.name, **extra}
        rows = frappe.get_all("Ledger Entry", filters, ["account_dr", "account_cr", "amount", "rule_code"], order_by="line_no")
        return [(row.account_dr, row.account_cr, Decimal(str(row.amount)), row.rule_code) for row in rows]

    def deferred(self, **values):
        data = {
            "doctype": "Deferred Income", "organization": self.payer, "posting_date": "2026-01-15",
            "counterparty": self.customer, "contract": self.customer_contract, "item": self.service,
            "amount": 1000, "start_month": "2026-02-15", "months": 3,
        }
        data.update(values)
        doc = frappe.get_doc(data).insert(ignore_permissions=True)
        doc.submit()
        return doc

    def recognition(self, day, done, total=100, contract_amount=12000, **values):
        data = {
            "doctype": "Revenue Recognition", "organization": self.payer, "posting_date": day,
            "counterparty": self.customer, "contract": self.customer_contract, "item": self.service,
            "contract_amount": contract_amount, "method": "works_share", "done_amount": done, "total_amount": total,
        }
        data.update(values)
        doc = frappe.get_doc(data).insert(ignore_permissions=True)
        doc.submit()
        return doc

    def closing(self, period):
        return frappe.get_doc({"doctype": CLOSING, "organization": self.payer, "period": period}).insert(ignore_permissions=True)


class TestDeferredIncome(DeferredCase):
    def test_schedule_sums_to_the_amount(self):
        """The rounding difference goes to the last month."""
        self.assertEqual(svc.schedule(1000, 3), [Decimal("333.33"), Decimal("333.33"), Decimal("333.34")])
        self.assertEqual(sum(svc.schedule("100.01", 7)), Decimal("100.01"))

    def test_prepayment_goes_to_69(self):
        """AC1: Дт 361 (К; Д; ДР = документ) Кт 69, no revenue at the date of the prepayment."""
        doc = self.deferred()
        self.assertEqual(self.ledger(doc), [("361", "69", Decimal("1000"), "ДМП-1")])
        self.assertEqual(frappe.db.get_value("Deferred Income", doc.name, "start_month").isoformat(), "2026-02-01")
        self.assertEqual(Decimal(str(doc.monthly_amount)), Decimal("333.33"))

    def test_closing_moves_69_to_703_month_by_month(self):
        """AC1: К1 of February, March and April move 333,33 / 333,33 / 333,34 from 69 to 703; January and May — nothing."""
        self.deferred()
        expected = {"2026-01-01": None, "2026-02-01": "333.33", "2026-03-01": "333.33", "2026-04-01": "333.34", "2026-05-01": None}
        moved = Decimal(0)
        for period, amount in expected.items():
            closing = self.closing(period)
            result = step_k1.run_k1(closing)
            rows = self.ledger(closing, rule_code="К1")
            if amount is None:
                self.assertEqual((rows, result.entries_count), ([], 0), period)
                continue
            self.assertEqual(rows, [("69", "703", Decimal(amount), "К1")], period)
            moved += Decimal(amount)
        self.assertEqual(moved, Decimal("1000"))

    def test_closing_again_does_not_duplicate(self):
        self.deferred()
        closing = self.closing("2026-02-01")
        step_k1.run_k1(closing)
        step_k1.run_k1(closing)
        self.assertEqual(self.ledger(closing, rule_code="К1"), [("69", "703", Decimal("333.33"), "К1")])

    def test_cancelled_document_is_not_moved(self):
        doc = self.deferred()
        doc.cancel()
        closing = self.closing("2026-02-01")
        step_k1.run_k1(closing)
        self.assertEqual(self.ledger(closing, rule_code="К1"), [])

    def test_one_month_is_rejected(self):
        with self.assertRaises(frappe.ValidationError):
            self.deferred(months=1)

    def test_cancel_after_a_closing_is_rejected(self):
        doc = self.deferred()
        closing = self.closing("2026-02-01")
        closing.submit()
        with self.assertRaises(frappe.ValidationError):
            doc.cancel()


class TestRevenueRecognition(DeferredCase):
    def act(self, day="2026-02-10", amount=5000, vat=1000):
        return make_doc(
            "Service Act", self.payer, counterparty=self.customer, contract=self.customer_contract, currency=self.currency,
            exchange_rate=1, exchange_multiplicity=1, posting_date=day,
            services=[{"idx": 1, "item": self.service, "amount": amount, "vat_amount": vat, "total": amount + vat}],
        )

    def test_degree_of_completion_by_works_and_by_costs(self):
        self.assertEqual(svc.completion_percent(25, 100), Decimal("25.0000"))
        self.assertEqual(svc.completion_percent(1, 3), Decimal("33.3333"))
        self.assertEqual(svc.cumulative_revenue(12000, "33.3333"), Decimal("4000.00"))
        doc = self.recognition("2026-01-31", 400, total=1600, method="cost_share")
        self.assertEqual((doc.completion_percent, doc.amount), (25, 3000))

    def test_revenue_is_recognized_by_the_degree_of_completion(self):
        """AC2: 25 % of 12 000 → Дт 361 Кт 703 3 000; the next date posts the growth only."""
        first = self.recognition("2026-01-31", 25)
        self.assertEqual(self.ledger(first), [("361", "703", Decimal("3000"), "ВД-1")])
        second = self.recognition("2026-02-28", 60)
        self.assertEqual((second.cumulative_revenue, second.previous_revenue, second.amount), (7200, 3000, 4200))
        self.assertEqual(self.ledger(second), [("361", "703", Decimal("4200"), "ВД-1")])

    def test_no_growth_is_rejected(self):
        self.recognition("2026-01-31", 25)
        with self.assertRaises(frappe.ValidationError):
            self.recognition("2026-02-28", 25)

    def test_act_does_not_post_the_recognized_revenue_again(self):
        """AC2: the act of 5 000 + VAT 1 000 after a recognition of 3 000 posts Дт 361 Кт 703 only 3 000, the VAT in full."""
        self.recognition("2026-01-31", 25)
        result = by_code(entries(self.act()))
        self.assertEqual((result["АВР-1"]["account_dr"], result["АВР-1"]["account_cr"]), ("361", "703"))
        self.assertEqual(Decimal(str(result["АВР-1"]["amount"])), Decimal("3000"))
        self.assertEqual(Decimal(str(result["АВР-3"]["amount"])), Decimal("1000"))
        # 703 in total: the recognition 3 000 + the act 3 000 − VAT 1 000 = 5 000, the net of the act, not 8 000

    def test_act_without_recognition_is_posted_in_full(self):
        result = by_code(entries(self.act()))
        self.assertEqual(Decimal(str(result["АВР-1"]["amount"])), Decimal("6000"))

    def test_act_smaller_than_the_recognized_revenue_posts_no_revenue(self):
        """The net of the act is covered in full: АВР-1 keeps only the VAT of the debt, АВР-3 takes it off 703 — 703 gets nothing."""
        self.recognition("2026-01-31", 50)
        result = by_code(entries(self.act(amount=2000, vat=400)))
        self.assertEqual(Decimal(str(result["АВР-1"]["amount"])), Decimal("400"))
        self.assertEqual(Decimal(str(result["АВР-3"]["amount"])), Decimal("400"))

    def test_next_recognition_counts_the_act_once(self):
        """AC2: the revenue booked by the date is the recognition 3 000 + the part of the act 5 000 not covered (2 000): the next
        recognition of 7 200 in total is 2 200, so 703 gets 7 200 in all (3 000 + 2 000 + 2 200) and nothing twice."""
        self.recognition("2026-01-31", 25)
        act = frappe._dict(self.act())
        with mock.patch.object(svc, "_posted_acts", return_value=[act]):
            doc = frappe.get_doc(
                {
                    "doctype": "Revenue Recognition", "organization": self.payer, "posting_date": "2026-02-28",
                    "counterparty": self.customer, "contract": self.customer_contract, "item": self.service,
                    "contract_amount": 12000, "method": "works_share", "done_amount": 60, "total_amount": 100,
                }
            ).insert(ignore_permissions=True)
        self.assertEqual((doc.previous_revenue, doc.cumulative_revenue, doc.amount), (5000, 7200, 2200))
