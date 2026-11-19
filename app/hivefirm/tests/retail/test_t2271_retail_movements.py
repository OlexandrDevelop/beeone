# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2271 AC2/AC4: movements of POS Cash Movement, POS Return and Retail Sales Report Doc; Customer Order and
Service Act register declarations.

Source of truth: docs/роздріб/службове-внесення-видача.md, docs/роздріб/повернення-по-чеку.md,
docs/роздріб/звіт-про-роздрібні-продажі.md («Рухи по регістрах»), docs/продажі/замовлення-покупця.md,
docs/продажі/акт-виконаних-робіт.md.
"""

from unittest.mock import patch

import frappe
from frappe.beeone.registers import meta as reg_meta

from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories.retail import make_fiscalized_pos_receipt, make_pos_cash_balance


class RetailCase(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from hivefirm.company.settings import clear_settings_cache

        from hivefirm.tests.factories.company import make_currency

        frappe.db.set_single_value("HiveFirm Settings", "use_retail", 1)
        # a fresh site has no accounting currency: the contract, price type and register need one
        if not frappe.db.get_single_value("HiveFirm Settings", "accounting_currency"):
            frappe.db.set_single_value("HiveFirm Settings", "accounting_currency", make_currency("UAH").name)
        clear_settings_cache()
        # POS Shift.validate calls `super().validate()`, which no base class has (reported separately): the shift is
        # only a link here, so its own validation is skipped
        patcher = patch("hivefirm.retail.doctype.pos_shift.pos_shift.POSShift.validate", lambda self: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def receipt(self):
        """A fiscalized receipt in a shift of a register with a retail price type."""
        from hivefirm.company.doctype.bank_account.bank_account_form import accounting_currency
        from hivefirm.tests.factories.company import make_user
        from hivefirm.tests.factories.pricing import make_price_type
        from hivefirm.tests.factories.retail import make_pos_register, make_pos_shift

        from hivefirm.tests.factories import make
        from hivefirm.tests.factories.counterparties import make_counterparty_contract

        user = make_user(roles=["Касир"]).name
        currency = accounting_currency()
        organization = make("Organization").name
        customer = frappe.get_all("Counterparty", filters={"predefined_id": "retail_customer"}, pluck="name")[0]
        contract = make_counterparty_contract(
            counterparty=customer, organization=organization, contract_kind="with_customer", settlement_currency=currency
        ).name
        register = make_pos_register(
            organization=organization,
            price_type=make_price_type(for_sale=1, amount_includes_vat=1, currency=currency).name,
            currency=currency,
            retail_customer=customer,
            retail_contract=contract,
            allow_negative_stock=1,
            cashiers=[{"user": user, "can_close_shift": 1}],
        )
        shift = make_pos_shift(pos_register=register.name, cashier=user)
        return make_fiscalized_pos_receipt(shift=shift.name, vat_taxation="not_taxable")


def _rows(register, doc):
    return frappe.get_all(
        register,
        filters={"registrar_type": doc.doctype, "registrar": doc.name},
        fields=["*"],
        order_by="line_no asc, creation asc",
    )


class TestDeclarations(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        reg_meta.clear_cache()

    def test_customer_order_declares_calendar_and_resources(self):
        registers = reg_meta.movement_registers("Customer Order")
        for name in ("Customer Orders Register", "Stock", "Payment Calendar", "Resource Load Register"):
            self.assertIn(name, registers)

    def test_service_act_declares_vat_first_event(self):
        self.assertIn("VAT First Event", reg_meta.movement_registers("Service Act"))

    def test_retail_documents_declare_registers(self):
        self.assertEqual(
            set(reg_meta.movement_registers("POS Cash Movement")), {"POS Cash Register", "Cash Balance"}
        )
        self.assertTrue(
            {"Stock", "Sales Register", "POS Cash Register", "Acquiring Settlements"}
            <= set(reg_meta.movement_registers("POS Return"))
        )
        self.assertIn("VAT First Event", reg_meta.movement_registers("Retail Sales Report Doc"))


class TestPOSCashMovement(RetailCase):
    def _movement(self, kind, amount=40):
        receipt = self.receipt()
        make_pos_cash_balance(receipt.pos_register, 500)
        register = frappe.get_doc("POS Register", receipt.pos_register)
        doc = frappe.get_doc(
            {
                "doctype": "POS Cash Movement",
                "posting_date": frappe.utils.today(),
                "posting_time": "10:00:00",
                "operation_kind": kind,
                "organization": register.organization,
                "pos_register": register.name,
                "shift": receipt.shift,
                "cash_box": register.cash_box,
                "counterparty_kind": "cash_box",
                "amount": amount,
                "currency": register.currency,
                "cashier": receipt.cashier,
                "receipt_status": "fiscalized",
            }
        )
        doc.insert(ignore_permissions=True)
        return doc

    def test_service_in_is_a_pos_cash_receipt_and_a_cash_box_expense(self):
        doc = self._movement("service_in")
        doc.submit()
        (pos,) = _rows("POS Cash Register", doc)
        self.assertEqual((pos.amount, pos.direction, pos.movement_kind), (40, "receipt", "service_in"))
        (cash,) = _rows("Cash Balance", doc)
        self.assertEqual((cash.amount_currency, cash.direction, cash.cash_account), (-40, "expense", doc.cash_box))

    def test_service_out_is_a_pos_cash_expense_and_a_cash_box_receipt(self):
        doc = self._movement("service_out")
        doc.submit()
        (pos,) = _rows("POS Cash Register", doc)
        self.assertEqual((pos.amount, pos.direction), (-40, "expense"))
        (cash,) = _rows("Cash Balance", doc)
        self.assertEqual((cash.amount_currency, cash.direction), (40, "receipt"))

    def test_bank_counterparty_writes_no_cash_balance(self):
        doc = self._movement("service_out")
        doc.counterparty_kind = "bank"
        self.assertEqual(doc.make_movements()["Cash Balance"], [])

    def test_draft_status_writes_nothing(self):
        doc = self._movement("service_in")
        doc.receipt_status = "draft"
        self.assertEqual(doc.make_movements(), {})

    def test_cancel_removes_the_movements(self):
        doc = self._movement("service_in")
        doc.submit()
        doc.cancel()
        self.assertEqual(_rows("POS Cash Register", doc), [])
        self.assertEqual(_rows("Cash Balance", doc), [])


class TestPOSReturn(RetailCase):
    def _return(self, **values):
        receipt = self.receipt()
        row = receipt.inventory[0]
        data = {
            "doctype": "POS Return",
            "posting_date": frappe.utils.today(),
            "posting_time": "11:00:00",
            "receipt": receipt.name,
            "organization": receipt.organization,
            "pos_register": receipt.pos_register,
            "shift": receipt.shift,
            "warehouse": receipt.warehouse,
            "cashier": receipt.cashier,
            "counterparty": receipt.counterparty,
            "contract": receipt.contract,
            "currency": receipt.currency,
            "business_line": receipt.business_line,
            "reason": "брак",
            "receipt_status": "fiscalized",
            "document_amount": 100,
            "inventory": [
                {
                    "receipt_row": row.idx,
                    "item": row.item,
                    "qty": 1,
                    "uom": row.uom,
                    "conversion_factor": 1,
                    "price": 100,
                    "amount": 100,
                    "vat_rate": row.vat_rate,
                    "vat_amount": 0,
                    "total": 100,
                    "restock": 1,
                }
            ],
            "payments": [{"payment_kind": "cash", "amount": 100}],
        }
        data.update(values)
        doc = frappe.get_doc(data)
        doc.insert(ignore_permissions=True)
        return receipt, doc

    def test_return_restocks_reverses_sales_and_pays_out_cash(self):
        receipt, doc = self._return()
        make_pos_cash_balance(doc.pos_register, 500)
        doc.submit()
        (stock,) = _rows("Stock", doc)
        self.assertEqual((stock.qty, stock.direction, stock.item), (1, "receipt", doc.inventory[0].item))
        (in_warehouses,) = _rows("Stock In Warehouses", doc)
        self.assertEqual((in_warehouses.qty, in_warehouses.direction), (1, "receipt"))
        (sale,) = _rows("Sales Register", doc)
        self.assertEqual((sale.qty, sale.amount, sale.amount_currency), (-1, -100, -100))
        self.assertEqual((sale.sales_document_type, sale.sales_document), ("POS Return", doc.name))
        (cash,) = _rows("POS Cash Register", doc)
        self.assertEqual((cash.amount, cash.direction, cash.movement_kind), (-100, "expense", "return"))

    def test_no_restock_writes_no_stock(self):
        _receipt, doc = self._return()
        doc.inventory[0].restock = 0
        movements = doc.make_movements()
        self.assertEqual(movements["Stock"], [])
        self.assertEqual(movements["Stock In Warehouses"], [])
        self.assertEqual(len(movements["Sales Register"]), 1)

    def test_card_refund_is_an_acquiring_expense(self):
        _receipt, doc = self._return(payments=[{"payment_kind": "card", "amount": 100, "rrn": "1"}])
        movements = doc.make_movements()
        self.assertEqual(movements["POS Cash Register"], [])
        (acquiring,) = movements["Acquiring Settlements"]
        self.assertEqual((acquiring["amount"], acquiring["direction"]), (-100, "expense"))

    def test_cash_refund_above_the_balance_is_refused(self):
        # the receipt put 100 into the register: a refund of 150 leaves it negative
        _receipt, doc = self._return(payments=[{"payment_kind": "cash", "amount": 150}])
        with self.assertRaises(frappe.ValidationError) as caught:
            doc.submit()
        self.assertIn("У касі РРО недостатньо готівки для повернення", str(caught.exception))

    def test_draft_writes_nothing(self):
        _receipt, doc = self._return(receipt_status="draft")
        self.assertEqual(doc.make_movements(), {})


class TestRetailSalesReportDoc(HiveFirmTestCase):
    def test_non_automated_report_is_not_a_stub(self):
        from hivefirm.retail.doctype.retail_sales_report_doc.retail_sales_report_doc import RetailSalesReportDoc

        doc = frappe.new_doc("Retail Sales Report Doc")
        self.assertIsInstance(doc, RetailSalesReportDoc)
        self.assertEqual(
            set(doc.make_movements()),
            {"Stock", "Stock In Warehouses", "Sales Register", "Cash Balance", "Acquiring Settlements", "VAT First Event"},
        )

    def test_automated_report_writes_no_receipt_movements(self):
        doc = frappe.new_doc("Retail Sales Report Doc")
        doc.operation_kind = "automated"
        doc.sales_cash = 50
        movements = doc.make_movements()
        for register in ("Stock", "Sales Register", "Cash Balance", "Acquiring Settlements"):
            self.assertEqual(movements[register], [], register)
