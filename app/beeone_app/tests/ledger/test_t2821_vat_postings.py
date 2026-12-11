# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2821: VAT in the entries — the VAT without the right to the credit, the compensating liability, the minimum base, the VAT
of the import and of the landed costs of a non-payer, the returns in the first event, ВН-3 by `vat_taxation`.

Source of truth: docs/бухоблік/проводки-документів.md (ПДВ-6, ПН-1…ПН-3, ДВ-1, МДІ-2, МДІ-3, ПЗ-3, СЗ-4, СМ-5, ВН-3, ВН-9,
ВН-10), docs/пдв/перерахування.md («Тип кредиту», «Компенсуючі податкові зобов'язання і мінімальна база»),
docs/пдв/перша-подія-1С.md. A document carried over from 1С (`utp_map`) keeps its entries.
"""

from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.ledger.postings import vat as vat_rules
from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


def _from_1c():
    """The documents are taken for ones carried over from 1С."""
    return mock.patch.object(vat_rules, "from_1c", return_value=True)


def _messages():
    """The message log as JSON strings (as frappe.msgprint keeps them), read back as texts."""
    out = []
    for raw in frappe.local.message_log:
        try:
            out.append(frappe.parse_json(raw).get("message"))
        except Exception:
            out.append(str(raw))
    return out


# ---------------------------------------------------------------- AC1: the VAT without the right to the credit


class TestNonCreditVat(PostingCase):
    def _invoice(self, organization=None, **values):
        data = {
            "operation_kind": "invoice",
            "counterparty": self.supplier,
            "currency": self.currency,
            "total_vat": 200,
            "erpn_reg_number": "9000001",
            "credit_kind": "none",
            "purchase_document_type": "Purchase Receipt",
            "purchase_document": "ПН-T2821-NONE",
        }
        data.update(values)
        return make_doc("Incoming Tax Invoice", organization or self.payer, **data)

    def test_none_moves_all_the_vat_from_644_to_expenses_without_a_purchase_document(self):
        result = entries(self._invoice())
        self.assertEqual(codes(result), ["ПДВ-6"])
        self.assertEntry(result[0], "949", "644", 200, cr__counterparty=self.supplier)
        self.assertEqual(result[0]["subconto_cr"]["settlement_document"], ("Purchase Receipt", "ПН-T2821-NONE"))

    def test_pro_rata_moves_the_rest_and_credits_the_share(self):
        result = by_code(entries(self._invoice(credit_kind="pro_rata", credit_share=25)))
        self.assertEntry(result["ПДВ-4"], "641", "644", 50)
        self.assertEntry(result["ПДВ-6"], "949", "644", 150)

    def test_full_credit_and_unregistered_invoice_move_nothing(self):
        self.assertNotIn("ПДВ-6", codes(entries(self._invoice(credit_kind="full"))))
        self.assertEqual(entries(self._invoice(erpn_reg_number=None)), [])

    def test_adjustment_keeps_its_sign(self):
        result = by_code(entries(self._invoice(operation_kind="adjustment", total_vat=-40)))
        self.assertEntry(result["ПДВ-6"], "949", "644", -40)

    def test_non_payer_and_a_document_from_1c_move_nothing(self):
        self.assertEqual(entries(self._invoice(self.non_payer)), [])
        with _from_1c():
            self.assertEqual(entries(self._invoice()), [])

    def _receipt(self, **values):
        """A purchase receipt in the database (without its checks): a stock row and a service row with their VAT."""
        doc = frappe.get_doc({
            "doctype": "Purchase Receipt",
            "name": "ПН-T2821-" + frappe.generate_hash(length=6),
            "organization": self.payer,
            "counterparty": self.supplier,
            "contract": self.supplier_contract,
            "warehouse": self.warehouse,
            "posting_date": "2026-11-05",
            "posting_time": "10:00:00",
            "currency": self.currency,
            "inventory": [{"item": self.item, "qty": 1, "amount": 900, "vat_amount": 180, "total": 1080}],
            "expenses": [{"expense_account": "949", "amount": 100, "vat_amount": 20, "total": 120}],
            **values,
        })
        doc.db_insert()
        for child in doc.get_all_children():
            child.db_insert()
        return doc.name

    def test_none_goes_to_the_cost_of_the_rows_of_the_purchase_receipt(self):
        receipt = self._receipt()
        result = entries(self._invoice(purchase_document=receipt))
        self.assertEqual(codes(result), ["ПДВ-6", "ПДВ-6"])
        stock = next(e for e in result if e["account_dr"] != "949")
        self.assertEqual(stock["subconto_dr"].get("item"), self.item)
        self.assertEqual(stock["amount"], Decimal("180.00"))
        self.assertEqual(next(e for e in result if e["account_dr"] == "949")["amount"], Decimal("20.00"))
        self.assertEqual(sum(e["amount"] for e in result), Decimal(200))

    def test_receipt_with_vat_in_cost_leaves_nothing_on_644(self):
        receipt = self._receipt(vat_in_cost=1)
        self.assertEqual(entries(self._invoice(purchase_document=receipt)), [])


class TestVatInCostReceipt(PostingCase):
    def _receipt(self, **values):
        data = {
            "operation_kind": "from_supplier",
            "counterparty": self.supplier,
            "contract": self.supplier_contract,
            "warehouse": self.warehouse,
            "currency": self.currency,
            "inventory": [{"item": self.item, "qty": 2, "amount": 100, "vat_amount": 20, "total": 120}],
        }
        data.update(values)
        return make_doc("Purchase Receipt", self.payer, **data)

    def test_payer_takes_the_vat_into_the_stock_with_the_mark(self):
        plain = by_code(entries(self._receipt()))
        self.assertEqual(plain["ПН-1"]["amount"], Decimal(100))
        self.assertIn("ПН-3", plain)
        marked = by_code(entries(self._receipt(vat_in_cost=1)))
        self.assertEqual(marked["ПН-1"]["amount"], Decimal(120))
        self.assertNotIn("ПН-3", marked)

    def test_a_receipt_from_1c_keeps_its_entries(self):
        with _from_1c():
            result = by_code(entries(self._receipt(vat_in_cost=1)))
        self.assertEqual(result["ПН-1"]["amount"], Decimal(100))
        self.assertIn("ПН-3", result)


# ---------------------------------------------------------------- AC2: the compensating liability


class TestCompensatingLiability(PostingCase):
    def _stock(self, amount=-500):
        return {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -5, "amount": amount}]}

    def _write_off(self, kind="spoilage", organization=None, **values):
        data = {"operation_kind": kind, "warehouse": self.warehouse, "department": self.department, "compensating_vat": 1}
        data.update(values)
        return make_doc("Stock Write-off", organization or self.payer, **data)

    def test_write_off_with_the_mark_accrues_the_liability_on_the_cost(self):
        for kind in ("shortage", "spoilage", "to_expenses"):
            entry = by_code(entries(self._write_off(kind), self._stock()))["СЗ-4"]
            self.assertEntry(entry, "949", "643", 100)

    def test_rate_of_the_document_wins(self):
        rate7 = frappe.db.get_value("VAT Rate", {"rate": 7, "vat_kind": "taxable"})
        if not rate7:
            from beeone_app.tests.factories.products import make_vat_rate

            rate7 = make_vat_rate(rate=7).name
        entry = by_code(entries(self._write_off(compensating_vat_rate=rate7), self._stock()))["СЗ-4"]
        self.assertEqual(entry["amount"], Decimal("35.00"))

    def test_no_liability_without_the_mark_for_a_non_payer_or_from_1c(self):
        self.assertNotIn("СЗ-4", codes(entries(self._write_off(compensating_vat=0), self._stock())))
        self.assertNotIn("СЗ-4", codes(entries(self._write_off(organization=self.non_payer), self._stock())))
        with _from_1c():
            self.assertNotIn("СЗ-4", codes(entries(self._write_off(), self._stock())))

    def test_transfer_to_a_department_with_the_mark(self):
        doc = make_doc(
            "Stock Transfer", self.payer, operation_kind="to_department", warehouse_from=self.warehouse,
            department=self.department, compensating_vat=1,
        )
        result = by_code(entries(doc, self._stock(-250)))
        self.assertEntry(result["ПЗ-3"], "949", "643", 50)
        between = make_doc("Stock Transfer", self.payer, operation_kind="between_warehouses", compensating_vat=1,
            warehouse_from=self.warehouse, warehouse_to=self.warehouse)
        self.assertNotIn("ПЗ-3", codes(entries(between, self._stock(-250))))

    def _disposal(self, kind, **values):
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset(organization=self.payer).name
        data = {
            "operation_kind": kind,
            "compensating_vat_rate": self.vat20,
            "assets": [{"asset": asset, "cost": 1000, "depreciation_before": 400, "final_depreciation": 100, "residual_value": 500}],
        }
        data.update(values)
        return make_doc("Asset Disposal", self.payer, **data)

    def test_liquidation_of_an_asset_by_the_mark_on_the_residual_value(self):
        with mock.patch("beeone_app.ledger.postings.assets.asset_accounts", return_value=("104", "131")):
            marked = by_code(entries(self._disposal("write_off", compensating_vat=1)))
            plain = codes(entries(self._disposal("write_off")))
        self.assertEntry(marked["СМ-5"], "949", "643", 100)
        self.assertNotIn("СМ-5", plain)


# ---------------------------------------------------------------- AC3: the minimum base


class TestMinimumBase(PostingCase):
    def _shipment(self, amount, vat, **values):
        data = {
            "operation_kind": "sale",
            "counterparty": self.customer,
            "contract": self.customer_contract,
            "warehouse": self.warehouse,
            "currency": self.currency,
            "vat_taxation": "taxable",
            "inventory": [{"idx": 1, "item": self.item, "qty": 1, "amount": amount, "vat_rate": self.vat20, "vat_amount": vat,
                "total": amount + vat, "stock_owner": "own"}],
        }
        data.update(values)
        return make_doc("Sales Shipment", self.payer, **data)

    def _stock(self, cost=600):
        return {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -1, "amount": -cost, "line_no": 1}]}

    def setUp(self):
        super().setUp()
        frappe.local.message_log = []
        cost = mock.patch("beeone_app.ledger.postings.sales_shipment_cost.ledger_cost_on_posting", return_value=False)
        cost.start()
        self.addCleanup(cost.stop)

    def test_sale_below_the_price_of_acquisition_gives_the_vat_of_the_difference_and_a_warning(self):
        result = by_code(entries(self._shipment(500, 100), self._stock(600)))
        self.assertEntry(result["ВН-9"], "949", "643", 20, cr__counterparty=self.customer)
        self.assertNotIn("ВН-10", result)
        self.assertTrue(any("нижче ціни придбання" in (m or "") for m in _messages()), _messages())

    def test_free_transfer_gives_the_vat_of_the_cost_and_moves_the_cost_to_949(self):
        result = entries(self._shipment(0, 0), self._stock(600))
        found = by_code(result)
        self.assertEntry(found["ВН-9"], "949", "643", 120)
        self.assertEqual((found["ВН-10"]["account_dr"], found["ВН-10"]["amount"]), ("949", Decimal("600.00")))
        self.assertEqual(found["ВН-10"]["account_cr"], by_code(result)["ВН-4"]["account_dr"])
        self.assertNotIn("ВН-1", found)
        self.assertTrue(any("Безоплатна передача" in (m or "") for m in _messages()), _messages())

    def test_sale_at_or_above_the_cost_untaxed_export_and_from_1c_give_nothing(self):
        self.assertNotIn("ВН-9", codes(entries(self._shipment(600, 120), self._stock(600))))
        self.assertNotIn("ВН-9", codes(entries(self._shipment(500, 0, vat_taxation="export"), self._stock(600))))
        with _from_1c():
            self.assertEqual([c for c in codes(entries(self._shipment(0, 0), self._stock(600))) if c in ("ВН-9", "ВН-10")], [])

    def test_free_transfer_of_an_asset(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset(organization=self.payer).name
        doc = make_doc("Asset Disposal", self.payer, operation_kind="free_transfer", compensating_vat_rate=self.vat20,
            assets=[{"asset": asset, "cost": 1000, "depreciation_before": 500, "residual_value": 500}])
        with mock.patch("beeone_app.ledger.postings.assets.asset_accounts", return_value=("104", "131")):
            result = by_code(entries(doc))
        self.assertEntry(result["СМ-5"], "949", "643", 100)
        self.assertTrue(any("Безоплатна передача необоротного активу" in (m or "") for m in _messages()))

    def test_sale_of_an_asset_below_the_residual_value(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset(organization=self.payer).name
        doc = make_doc("Asset Disposal", self.payer, operation_kind="sale", sale_document="ВН-T2821-1",
            assets=[{"asset": asset, "cost": 1000, "residual_value": 500}])
        with mock.patch("beeone_app.ledger.postings.assets.asset_accounts", return_value=("104", "131")), \
                mock.patch.object(vat_rules, "_sale_row", return_value=(Decimal(300), self.vat20)):
            result = by_code(entries(doc))
        self.assertEntry(result["СМ-5"], "949", "643", 40)
        with mock.patch("beeone_app.ledger.postings.assets.asset_accounts", return_value=("104", "131")), \
                mock.patch.object(vat_rules, "_sale_row", return_value=(Decimal(500), self.vat20)):
            self.assertNotIn("СМ-5", codes(entries(doc)))


# ---------------------------------------------------------------- AC4: import and landed costs of a non-payer


class TestImportAndLandedCosts(PostingCase):
    def _declaration(self, organization, **values):
        data = {
            "customs": self.supplier,
            "customs_contract": self.contract(organization, self.supplier, kind="other"),
            "vat_total": 240,
            "goods": [{"item": self.item, "warehouse": self.warehouse, "customs_value": 1000, "duty_amount": 100,
                "excise_amount": 50, "fee_amount": 30, "vat_amount": 240}],
        }
        data.update(values)
        return make_doc("Customs Import Declaration", organization, **data)

    def test_payer_credits_the_import_vat_fees_and_excise_go_to_the_cost(self):
        result = entries(self._declaration(self.payer))
        found = by_code(result)
        self.assertEqual((found["МДІ-2"]["account_dr"], found["МДІ-2"]["amount"]), ("644", Decimal(240)))
        mdi_3 = sorted(e["amount"] for e in result if e["rule_code"] == "МДІ-3")
        self.assertEqual(mdi_3, [Decimal(30), Decimal(50)])
        stock = found["МДІ-1"]["account_dr"]
        self.assertTrue(all(e["account_dr"] == stock and e["account_cr"] == "377" for e in result if e["rule_code"] == "МДІ-3"))

    def test_non_payer_takes_the_import_vat_into_the_cost(self):
        result = by_code(entries(self._declaration(self.non_payer)))
        self.assertEqual(result["МДІ-2"]["account_dr"], result["МДІ-1"]["account_dr"])
        self.assertEqual(result["МДІ-2"]["subconto_dr"].get("item"), self.item)
        self.assertEqual(result["МДІ-2"]["amount"], Decimal(240))

    def test_the_excise_is_in_the_vat_base_of_the_row(self):
        from beeone_app.purchases.doctype.customs_import_declaration import customs_import_declaration_form as form

        row = frappe._dict(customs_value=1000, duty_amount=100, excise_amount=50, fee_amount=30, vat_rate=self.vat20)
        form.count_vat(row)
        self.assertEqual(row.vat_amount, 230.0)
        doc = frappe._dict(goods=[row])
        form.recalc_totals(doc)
        self.assertEqual((doc.excise_total, doc.fee_total), (50.0, 30.0))

    def _landed(self, organization, **values):
        data = {
            "counterparty": self.supplier,
            "contract": self.contract(organization, self.supplier),
            "currency": self.currency,
            "document_amount": 100,
            "vat_amount": 20,
            "amount_includes_vat": 0,
            "allocation": [{"idx": 1, "item": self.item, "allocated_amount": 60}, {"idx": 2, "item": self.item, "allocated_amount": 40}],
        }
        data.update(values)
        return make_doc("Landed Cost", organization, **data)

    def _dv_1(self, doc):
        return [e["amount"] for e in entries(doc) if e["rule_code"] == "ДВ-1"]

    def test_non_payer_takes_the_vat_of_the_landed_costs_into_the_stock(self):
        self.assertEqual(self._dv_1(self._landed(self.non_payer)), [Decimal("72.00"), Decimal("48.00")])
        self.assertNotIn("ДВ-2", codes(entries(self._landed(self.non_payer))))

    def test_payer_with_the_price_with_vat_takes_the_stock_without_vat(self):
        doc = self._landed(self.payer, document_amount=120, amount_includes_vat=1,
            allocation=[{"idx": 1, "item": self.item, "allocated_amount": 72}, {"idx": 2, "item": self.item, "allocated_amount": 48}])
        self.assertEqual(self._dv_1(doc), [Decimal("60.00"), Decimal("40.00")])
        self.assertEqual(by_code(entries(doc))["ДВ-2"]["amount"], Decimal(20))
        # the price without VAT of a payer: unchanged
        self.assertEqual(self._dv_1(self._landed(self.payer)), [Decimal(60), Decimal(40)])


# ---------------------------------------------------------------- AC5: ВН-3 by `vat_taxation`, the returns in the first event


class TestShipmentVatTaxation(PostingCase):
    def test_vn_3_only_for_a_taxable_shipment(self):
        for taxation, expected in (("taxable", True), ("not_taxable", False), ("export", False)):
            doc = make_doc("Sales Shipment", self.payer, operation_kind="sale", counterparty=self.customer,
                contract=self.customer_contract, currency=self.currency, vat_taxation=taxation,
                inventory=[{"idx": 1, "item": self.item, "qty": 1, "amount": 100, "vat_amount": 20, "total": 120}])
            with mock.patch("beeone_app.vat.first_event_1c.event_first_vat", return_value=Decimal(20)):
                self.assertEqual("ВН-3" in codes(entries(doc)), expected, taxation)


class TestFirstEventReturns(PostingCase):
    def _insert(self, doctype, **values):
        doc = frappe.get_doc({
            "doctype": doctype,
            "name": f"T2821-{frappe.generate_hash(length=8)}",
            "organization": self.payer,
            "posting_date": "2026-11-05",
            "posting_time": "10:00:00",
            "docstatus": 1,
            "reflect_in_ledger": 1,
            "vat_taxation": "taxable",
            **values,
        })
        doc.db_insert()
        return doc

    def test_returns_lower_the_shipped_balance(self):
        from beeone_app.vat import first_event_1c as fe

        def balance(side, contract):
            return fe.balance(side, self.payer, contract, None, "2026-11-10", "10:00:00", events_inclusive=True,
                payments_inclusive=True)

        self.assertEqual(balance("sale", self.customer_contract), 0)
        self._insert("Customer Return", operation_kind="from_customer", counterparty=self.customer,
            contract=self.customer_contract, document_amount=120)
        self.assertEqual(balance("sale", self.customer_contract), Decimal(-120))
        self._insert("Supplier Return", operation_kind="to_supplier", counterparty=self.supplier,
            contract=self.supplier_contract, document_amount=60)
        self.assertEqual(balance("purchase", self.supplier_contract), Decimal(-60))
        # a return later than the moment does not count
        self._insert("Customer Return", operation_kind="from_customer", counterparty=self.customer,
            contract=self.customer_contract, document_amount=999, posting_date="2026-11-20")
        self.assertEqual(balance("sale", self.customer_contract), Decimal(-120))

    def test_payment_after_a_return_is_a_first_event(self):
        """A shipment of 120 returned in full: the next payment of 120 pays no debt, its VAT is the first event."""
        from beeone_app.vat import first_event_1c as fe

        self._insert("Sales Shipment", operation_kind="sale", counterparty=self.customer, contract=self.customer_contract,
            document_amount=120, posting_date="2026-11-03")
        self._insert("Customer Return", operation_kind="from_customer", counterparty=self.customer,
            contract=self.customer_contract, document_amount=120)
        payment = make_doc("Bank Receipt", self.payer, operation_kind="customer_payment", name="T2821-PAY",
            payment_details=[frappe._dict(contract=self.customer_contract, payment_amount=120, vat_amount=20)])
        self.assertEqual(fe.payment_first_vat(payment), Decimal("20.00"))
        # a payment carried over from 1С: its first event is counted as before, without the returns
        with _from_1c():
            self.assertEqual(fe.payment_first_vat(payment), Decimal("0.00"))
