# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2826: Commission Agent Report — VAT of the commission by the agent's status and rate, currency amounts of a foreign
contract, ЗКН-2 split 6431 / 6432 by the first event."""

from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc, posting_case_class, sides

PostingCase = posting_case_class()


class TestCommissionAgentReportT2826(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", "use_commission_out", 1)
        clear_settings_cache()
        self.agent = self.supplier
        frappe.db.set_value("Counterparty", self.agent, "itn", "123456789012")
        self.agent_contract = self.contract(self.payer, self.agent, "with_commission_agent")

    def _doc(self, organization=None, rows=None, **values):
        data = {
            "counterparty": self.agent,
            "contract": self.agent_contract,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "department": self.department,
            "commission_amount": 120,
            "inventory": rows or [{"item": self.item, "qty": 4, "amount": 2000, "vat_amount": 400, "total": 2400, "idx": 1}],
        }
        data.update(values)
        return make_doc("Commission Agent Report", organization or self.payer, **data)

    def test_ac1_payer_agent_vat_20(self):
        result = by_code(entries(self._doc()))
        self.assertEntry(result["ЗКН-4"], "93", "361", 100)
        self.assertEntry(result["ЗКН-5"], "644", "361", 20)

    def test_ac1_rate_of_the_rows_is_used(self):
        rows = [{"item": self.item, "qty": 1, "amount": 1000, "vat_amount": 70, "total": 1070, "idx": 1}]
        result = by_code(entries(self._doc(rows=rows, commission_amount=107)))
        self.assertEntry(result["ЗКН-4"], "93", "361", 100)
        self.assertEntry(result["ЗКН-5"], "644", "361", 7)

    def test_ac1_non_payer_agent_gives_no_vat(self):
        frappe.db.set_value("Counterparty", self.agent, "itn", None)
        result = by_code(entries(self._doc()))
        self.assertEntry(result["ЗКН-4"], "93", "361", 120)
        self.assertNotIn("ЗКН-5", result)

    def test_ac1_zero_rate_gives_no_vat(self):
        rows = [{"item": self.item, "qty": 1, "amount": 1000, "vat_amount": 0, "total": 1000, "idx": 1}]
        result = by_code(entries(self._doc(rows=rows, commission_amount=120)))
        self.assertEntry(result["ЗКН-4"], "93", "361", 120)
        self.assertNotIn("ЗКН-5", result)

    def test_ac2_foreign_contract_currency_amounts(self):
        from beeone_app.tests.factories.company import make_currency

        usd = make_currency("USD").name
        doc = self._doc(currency=usd, exchange_rate=40, commission_amount=120)
        with mock.patch(
            "beeone_app.ledger.postings.commission_agent_report._contract_values",
            return_value={"settlement_currency": usd},
        ):
            result = by_code(entries(doc))
        net, vat = result["ЗКН-4"], result["ЗКН-5"]
        self.assertEqual(net["amount"], Decimal("4000.00"))
        self.assertEqual(Decimal(str(net["currency_amount_cr"])), Decimal("100.00"))
        self.assertEqual(vat["amount"], Decimal("800.00"))
        self.assertEqual(Decimal(str(vat["currency_amount_cr"])), Decimal("20.00"))

    def test_ac3_zkn_2_first_event_split(self):
        # prepayment of the principal covers 1200 of the 2400 sale: half of the VAT is confirmed (6431), half is the first event
        with mock.patch("beeone_app.vat.first_event_1c.balance", return_value=Decimal(-1200)):
            result = entries(self._doc(document_amount=2400))
        zkn_2 = {sides(e)[1]: e["amount"] for e in result if e["rule_code"] == "ЗКН-2"}
        self.assertEqual(zkn_2, {"6432": Decimal("200.00"), "6431": Decimal("200.00")})

    def test_ac3_zkn_2_fully_prepaid(self):
        with mock.patch("beeone_app.vat.first_event_1c.balance", return_value=Decimal(-5000)):
            result = entries(self._doc(document_amount=2400))
        zkn_2 = {sides(e)[1]: e["amount"] for e in result if e["rule_code"] == "ЗКН-2"}
        self.assertEqual(zkn_2, {"6431": Decimal("400.00")})
