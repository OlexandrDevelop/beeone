# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2788: cash on delivery, the commission and the delivery cost — the entries and the registers, the recognition of the transfer in the
bank statement, the report.

Source of truth: docs/доставка/гроші-і-проводки.md (М1…М10, ЕН-1, ЕН-2, НД-1…НД-3, «Розпізнавання у банківській виписці»),
docs/доставка/експрес-накладна.md («Рухи по регістрах»), docs/гроші/обмін-з-банком.md.
"""

from decimal import Decimal
import frappe

from beeone_app.delivery import constants as k
from beeone_app.delivery import emulator, recognition, settlement, statuses, waybill
from beeone_app.tests.delivery.harness import DeliveryCase


def ledger(doc):
    return frappe.get_all(
        "Ledger Entry", filters={"registrar_type": doc.doctype, "registrar": doc.name},
        fields=["rule_code", "account_dr", "account_cr", "amount", "subconto_dr_1", "subconto_cr_1", "subconto_dr_2", "subconto_cr_2"], order_by="line_no, rule_code")


def registers(doc, register):
    return frappe.get_all(register, filters={"registrar_type": doc.doctype, "registrar": doc.name}, fields=["*"])


class MoneyCase(DeliveryCase):
    def receive(self, doc):
        """The waybill goes through the service to «Отримана» (and is posted by the system when it has cash on delivery)."""
        for _step in range(4):
            emulator.advance(1)
            statuses.refresh([doc.name])
        return frappe.get_doc(k.WAYBILL, doc.name)

    def received(self, shipment=None, cod=True):
        return self.receive(self.created(shipment, cod=cod))


class TestPostingOfTheWaybill(MoneyCase):
    def test_received_cod_waybill_is_posted_with_en_1(self):
        shipment = self.shipment(qty=2, price=100)  # 240 with VAT
        doc = self.received(shipment)
        self.assertEqual((doc.state, doc.docstatus), ("received", 1))
        self.assertEqual(doc.cod_amount, 240)
        rows = ledger(doc)
        self.assertEqual([r.rule_code for r in rows], ["ЕН-1"])
        entry = rows[0]
        self.assertEqual((entry.account_dr, entry.account_cr, entry.amount), ("377", "361", Decimal("240")))
        self.assertEqual(entry.subconto_dr_1, self.np_counterparty)  # К = Nova Poshta, Д = the contract of the service
        self.assertEqual(entry.subconto_cr_1, self.customer)

    def test_the_registers_of_the_posting(self):
        doc = self.received()
        service = registers(doc, k.REGISTER)
        self.assertEqual([(r.direction, r.amount, r.waybill, r.provider) for r in service], [("receipt", 240, doc.name, k.PROVIDER_NP)])
        customer = registers(doc, "Customer Settlements")
        self.assertEqual([(r.direction, r.settlement_type, r.amount) for r in customer], [("expense", "debt", -240)])
        self.assertEqual(settlement.debt_of(doc.name), 240)

    def test_the_posting_date_is_the_date_of_the_receipt(self):
        doc = self.received()
        self.assertEqual(frappe.utils.getdate(doc.posting_date), frappe.utils.getdate(doc.received_at))

    def test_a_waybill_without_cash_on_delivery_has_no_movements(self):
        doc = self.received(cod=False)
        self.assertEqual(doc.state, "received")
        self.assertEqual(ledger(doc), [])
        self.assertEqual(registers(doc, k.REGISTER), [])
        self.assertEqual(settlement.debt_of(doc.name), 0)

    def test_refusal_and_return_have_no_entries(self):
        doc = self.created(cod=True)
        emulator.force_scenario(doc.number, "refusal")
        for _step in range(5):
            emulator.advance(1)
            statuses.refresh([doc.name])
        doc.reload()
        self.assertEqual(doc.state, "returned")
        self.assertEqual((doc.docstatus, ledger(doc), registers(doc, k.REGISTER)), (0, [], []))

    def test_an_order_without_a_shipment_gives_the_advance_en_2(self):
        order = self.order()
        draft = waybill.build_from_base(k.ORDER, order.name, setting=self.setting, cod=True)
        self.assertTrue(draft.cod_enabled)
        draft.update({"recipient_last_name": "Тестенко", "recipient_first_name": "Іван", "recipient_phone": "380671234567",
                      "recipient_city": self.lviv, "recipient_warehouse": self.office})
        draft.insert(ignore_permissions=True)
        waybill.create_in_provider(draft.name)
        doc = self.receive(draft)
        self.assertEqual((doc.docstatus, doc.last_error), (1, None))
        rows = ledger(doc)
        self.assertEqual([r.rule_code for r in rows], ["ЕН-2"])
        # the account of the advances of the customer comes from the settings of the ledger (361 by default, as in ПКО-2)
        self.assertEqual((rows[0].account_dr, rows[0].account_cr), ("377", "361"))
        customer = registers(doc, "Customer Settlements")
        self.assertEqual([(r.settlement_type, r.direction, r.settlement_document) for r in customer], [("advance", "receipt", doc.name)])

    def test_posting_needs_the_counterparty_of_the_service(self):
        frappe.db.set_value(k.PROVIDER, k.PROVIDER_NP, "counterparty", None)
        doc = self.received()
        self.assertEqual((doc.state, doc.docstatus), ("received", 0))
        self.assertIn("У служби доставки не вказано контрагента", doc.last_error)

    def test_the_cod_checks(self):
        shipment = self.shipment()
        doc = self.draft(shipment, cod=True)
        doc.cod_amount = 99999
        doc.save()
        self.assertIn("перевищує суму документа-основи", waybill.create_in_provider(doc.name)["message"])
        doc.reload()
        doc.cod_amount = 0
        doc.save()
        self.assertIn("більше нуля", waybill.create_in_provider(doc.name)["message"])

    def test_cod_amount_is_the_unpaid_rest_and_the_share_of_a_partial_waybill(self):
        shipment = self.shipment(qty=10, price=100)  # 1200
        doc = waybill.build_from_base(k.SHIPMENT, shipment.name, setting=self.setting, cod=True)
        self.assertEqual(doc.cod_amount, 1200)
        doc.items[0].qty = 5
        part = waybill.build_from_base(k.SHIPMENT, shipment.name, setting=self.setting, cod=True)
        self.assertEqual(part.cod_amount, 1200)  # nothing is sent yet: the whole rest is for the first waybill

    def test_unposting_is_refused_when_the_transfer_is_in(self):
        doc = self.received()
        frappe.db.set_value(k.WAYBILL, doc.name, "bank_receipt", "НР-X", update_modified=False)
        doc.reload()
        with self.assertRaisesRegex(frappe.ValidationError, "Спочатку скасуйте проведення надходження"):
            doc.cancel()
        frappe.db.set_value(k.WAYBILL, doc.name, "bank_receipt", None, update_modified=False)
        doc.reload()
        doc.cancel()
        self.assertEqual(registers(doc, k.REGISTER), [])

    def test_a_closed_period_posts_by_the_first_open_day(self):
        doc = self.created(cod=True)
        frappe.get_doc({"doctype": "Period Lock", "organization": self.org, "lock_date": frappe.utils.add_days(frappe.utils.nowdate(), 1)}).insert(ignore_permissions=True)
        for _step in range(4):
            emulator.advance(1)
            statuses.refresh([doc.name])
        doc.reload()
        self.assertEqual(doc.docstatus, 1)
        self.assertEqual(str(doc.posting_date), frappe.utils.add_days(frappe.utils.nowdate(), 2))
        self.assertIn("Період закрито", " ".join(e.text or "" for e in doc.events))


class TestTransferRecognition(MoneyCase):
    def setUp(self):
        super().setUp()
        self.account = self.bank_account()

    def waybills(self, count=2):
        # 600, 1200, ... with VAT: the commission of the emulator (1 % + 20 UAH) stays under the 5 % of the tolerance
        return [self.received(self.shipment(qty=n + 1, price=500)) for n in range(count)]

    def line(self, waybills, amount=None, purpose=None, **values):
        total = sum(w.cod_amount for w in waybills)
        numbers = ", ".join(w.number for w in waybills)
        from beeone_app.tests.factories.money import make_bank_statement_line

        data = {"counterparty_code": "31316718", "counterparty_name": 'ТОВ "НОВА ПОШТА"', **values}
        return make_bank_statement_line(
            bank_account=self.account, amount=amount if amount is not None else total - 40, operation_date=frappe.utils.nowdate(),
            payment_purpose=purpose or f"Переказ коштів за ЕН {numbers} (післяплата)", **data)

    def recognize(self, line):
        from beeone_app.money.bank_exchange import recognize

        recognize.recognize_line(line.name)
        return frappe.get_doc("Bank Statement Line", line.name)

    def test_the_numbers_are_taken_by_the_pattern_not_by_the_words(self):
        self.assertEqual(recognition.extract_numbers("ЕН 20450000000010, 59000123456789; ще 2045 0000 0000 11 і 12345"), ["20450000000010", "59000123456789", "20450000000011"])
        self.assertEqual(recognition.extract_numbers("без номерів 1234567890123"), [])
        self.assertEqual(recognition.extract_numbers("дубль 20450000000010 і 20450000000010"), ["20450000000010"])

    def test_the_difference_is_split_by_the_largest_remainder_to_the_kopeck(self):
        parts = recognition.split_by_cents(0.10, [1, 1, 1])
        self.assertEqual(round(sum(parts), 2), 0.10)
        self.assertEqual(sorted(parts, reverse=True), [0.04, 0.03, 0.03])
        self.assertEqual(recognition.split_by_cents(100, [240, 360]), [40.0, 60.0])

    def test_an_exact_transfer_with_the_commission_is_recognized(self):
        ways = self.waybills(2)
        line = self.recognize(self.line(ways))
        self.assertEqual((line.line_state, line.suggested_kind, line.suggested_document_type, line.counterparty), ("matched", "from_delivery_service", "Express Waybill", self.np_counterparty))
        self.assertEqual(line.suggested_document, ways[0].name)
        self.assertFalse(line.recognition_note)

    def test_the_document_closes_the_debt_by_the_number_of_the_waybill(self):
        from beeone_app.money.bank_exchange import create_documents

        ways = self.waybills(2)
        line = self.recognize(self.line(ways))  # 1800 - 40
        result = create_documents.create_documents([line.name], auto_post=True)
        self.assertEqual(result["errors"], 0, result["error_rows"])
        receipt = frappe.get_doc("Bank Receipt", frappe.db.get_value("Bank Receipt", {"statement_line": line.name}))
        self.assertEqual((receipt.operation_kind, receipt.docstatus, receipt.delivery_provider, receipt.document_amount), ("from_delivery_service", 1, k.PROVIDER_NP, 1760))
        rows = {r.waybill: r for r in receipt.delivery_breakdown}
        self.assertEqual({w.name: (r.cod_amount, r.commission, r.net_amount) for w, r in ((w, rows[w.name]) for w in ways)},
                         {ways[0].name: (600, 13.33, 586.67), ways[1].name: (1200, 26.67, 1173.33)})
        for w in ways:
            self.assertEqual(settlement.debt_of(w.name), 0)
            w.reload()
            self.assertEqual((w.bank_receipt, w.transferred_amount), (receipt.name, rows[w.name].net_amount))
        entries = {e.rule_code: e for e in ledger(receipt)}
        self.assertEqual(set(entries), {"НД-1", "НД-2"})
        self.assertEqual((entries["НД-1"].account_dr, entries["НД-1"].account_cr, entries["НД-1"].amount), ("311", "377", Decimal("1760")))
        self.assertEqual((entries["НД-2"].account_dr, entries["НД-2"].account_cr, entries["НД-2"].amount), ("93", "377", Decimal("40")))
        # the whole debt of the service 600 + 1200 is credited off 377: 1760 + 40
        self.assertEqual(entries["НД-1"].amount + entries["НД-2"].amount, Decimal("1800"))
        service = registers(receipt, k.REGISTER)
        self.assertEqual(sorted((r.waybill, r.amount, r.commission) for r in service), sorted((w.name, -w.cod_amount, -rows[w.name].commission) for w in ways))
        self.assertEqual(frappe.db.get_value("Bank Statement Line", line.name, "line_state"), "posted")

    def test_a_repeated_line_does_not_make_a_second_document_and_a_closed_waybill_is_not_matched(self):
        from beeone_app.money.bank_exchange import create_documents

        ways = self.waybills(1)
        first = self.recognize(self.line(ways, amount=590, external_id="ext-np-1"))
        made = create_documents.create_documents([first.name], auto_post=True)
        self.assertEqual((made["created_documents"], made["errors"]), (1, 0), made["error_rows"])
        self.assertEqual(settlement.debt_of(ways[0].name), 0)
        again = self.recognize(self.line(ways, amount=590))
        self.assertEqual(again.line_state, "new")
        self.assertIn(f"ЕН {ways[0].number} не знайдено / уже закрито", again.recognition_note)

    def test_a_difference_above_5_percent_stays_new_with_a_hint(self):
        ways = self.waybills(2)
        line = self.recognize(self.line(ways, amount=1000))  # 1800 expected, 1000 paid
        self.assertEqual(line.line_state, "new")
        self.assertIsNone(line.suggested_kind)
        self.assertIn("різниця 800", line.recognition_note)
        self.assertEqual(line.counterparty, self.np_counterparty)

    def test_more_than_the_sum_is_not_recognized(self):
        ways = self.waybills(1)
        line = self.recognize(self.line(ways, amount=ways[0].cod_amount + 1))
        self.assertEqual((line.line_state, line.suggested_kind), ("new", None))

    def test_an_unknown_number_stays_new(self):
        ways = self.waybills(1)
        line = self.recognize(self.line(ways, purpose="Переказ за ЕН 20450000099999"))
        self.assertEqual(line.line_state, "new")
        self.assertIn("не знайдено", line.recognition_note)

    def test_a_payer_that_is_not_a_service_is_left_to_the_general_rules(self):
        ways = self.waybills(1)
        line = self.recognize(self.line(ways, counterparty_code="12345678", counterparty_name="Інший платник"))
        self.assertNotEqual(line.suggested_kind, "from_delivery_service")

    def test_the_option_off_switches_the_rule_off(self):
        from beeone_app.company.settings import clear_settings_cache

        ways = self.waybills(1)
        frappe.db.set_single_value("BeeOne Settings", "use_delivery", 0)
        clear_settings_cache()
        line = self.recognize(self.line(ways))
        self.assertNotEqual(line.suggested_kind, "from_delivery_service")

    def test_the_commission_the_emulator_holds_is_within_the_tolerance(self):
        ways = self.waybills(2)
        line = emulator.make_statement_line(ways, self.account)
        self.assertEqual(line.amount, round(1800 - 2 * 20 - 0.01 * 1800, 2))
        self.assertEqual(self.recognize(line).suggested_kind, "from_delivery_service")

    def test_the_manual_breakdown_with_the_delivery_cost_gives_nd_3(self):
        ways = self.waybills(1)
        w = ways[0]
        receipt = frappe.get_doc({
            "doctype": "Bank Receipt", "operation_kind": "from_delivery_service", "organization": self.org, "bank_account": self.account,
            "posting_date": frappe.utils.nowdate(), "currency": self.currency, "exchange_rate": 1, "exchange_multiplicity": 1,
            "cash_flow_item": self.cash_flow_item, "delivery_provider": k.PROVIDER_NP, "delivery_contract": self.np_contract,
            "counterparty": self.np_counterparty, "document_amount": 550,
            "delivery_breakdown": [{"waybill": w.name, "commission": 20, "delivery_fee": 30}],
        })
        receipt.insert(ignore_permissions=True)
        row = receipt.delivery_breakdown[0]
        self.assertEqual((row.cod_amount, row.net_amount), (600, 550))
        receipt.submit()
        entries = {e.rule_code: e for e in ledger(receipt)}
        self.assertEqual(set(entries), {"НД-1", "НД-2", "НД-3"})
        self.assertEqual((entries["НД-3"].account_dr, entries["НД-3"].account_cr, entries["НД-3"].amount), ("631", "377", Decimal("30")))
        self.assertEqual(settlement.debt_of(w.name), 0)

    def test_the_checks_of_the_breakdown(self):
        w = self.waybills(1)[0]
        base = {
            "doctype": "Bank Receipt", "operation_kind": "from_delivery_service", "organization": self.org, "bank_account": self.account,
            "posting_date": frappe.utils.nowdate(), "currency": self.currency, "exchange_rate": 1, "exchange_multiplicity": 1,
            "cash_flow_item": self.cash_flow_item, "delivery_provider": k.PROVIDER_NP, "counterparty": self.np_counterparty,
        }
        wrong = frappe.get_doc({**base, "document_amount": 100, "delivery_breakdown": [{"waybill": w.name, "commission": 0}]})
        wrong.insert(ignore_permissions=True)
        with self.assertRaisesRegex(frappe.ValidationError, "не збігається з сумою платежу"):
            wrong.submit()
        empty = frappe.get_doc({**base, "document_amount": 100})
        empty.insert(ignore_permissions=True)
        with self.assertRaisesRegex(frappe.ValidationError, "Не заповнено розшифровку"):
            empty.submit()

    def test_a_waybill_is_closed_once(self):
        w = self.waybills(1)[0]
        base = {
            "doctype": "Bank Receipt", "operation_kind": "from_delivery_service", "organization": self.org, "bank_account": self.account,
            "posting_date": frappe.utils.nowdate(), "currency": self.currency, "exchange_rate": 1, "exchange_multiplicity": 1,
            "cash_flow_item": self.cash_flow_item, "delivery_provider": k.PROVIDER_NP, "counterparty": self.np_counterparty, "document_amount": 600,
            "delivery_breakdown": [{"waybill": w.name, "commission": 0}],
        }
        frappe.get_doc(base).insert(ignore_permissions=True).submit()
        second = frappe.get_doc(base).insert(ignore_permissions=True)
        with self.assertRaisesRegex(frappe.ValidationError, "уже закрито переказом"):
            second.submit()

    def test_unposting_the_receipt_restores_the_debt(self):
        w = self.waybills(1)[0]
        receipt = frappe.get_doc({
            "doctype": "Bank Receipt", "operation_kind": "from_delivery_service", "organization": self.org, "bank_account": self.account,
            "posting_date": frappe.utils.nowdate(), "currency": self.currency, "exchange_rate": 1, "exchange_multiplicity": 1,
            "cash_flow_item": self.cash_flow_item, "delivery_provider": k.PROVIDER_NP, "counterparty": self.np_counterparty, "document_amount": 600,
            "delivery_breakdown": [{"waybill": w.name, "commission": 0}]}).insert(ignore_permissions=True)
        receipt.submit()
        self.assertEqual(settlement.debt_of(w.name), 0)
        receipt.cancel()
        self.assertEqual(settlement.debt_of(w.name), 600)
        w.reload()
        self.assertEqual((w.bank_receipt, w.transferred_amount), (None, 0))


class TestReport(MoneyCase):
    def run_report(self, **filters):
        from beeone_app.sales.report.delivery_cash_on_delivery_report import delivery_cash_on_delivery_report as report

        columns, data, _m, _c, summary = report.execute({"organization": self.org, **filters})
        return data, {s["label"]: s["value"] for s in summary}

    def test_the_debt_of_the_service_is_the_balance_of_the_register(self):
        a = self.received(self.shipment(qty=2, price=100))
        b = self.created(self.shipment(qty=3, price=100), cod=True)
        data, summary = self.run_report()
        rows = {r["waybill"]: r for r in data}
        self.assertEqual(rows[a.name]["debt"], 240)
        self.assertEqual(summary["Борг НП"], 240)
        self.assertEqual(summary["Очікується отримання"], 360)
        register_balance = frappe.db.sql("select coalesce(sum(amount), 0) from `tabDelivery Settlements` where organization = %s", (self.org,))[0][0]
        self.assertEqual(float(register_balance), summary["Борг НП"])
        debt_only, _s = self.run_report(variant="debt")
        self.assertEqual([r["waybill"] for r in debt_only], [a.name])

    def test_an_overdue_transfer_is_marked(self):
        a = self.received()
        frappe.db.set_value(k.WAYBILL, a.name, "received_at", frappe.utils.add_days(frappe.utils.now_datetime(), -20), update_modified=False)
        data, summary = self.run_report(variant="overdue_transfers")
        self.assertEqual(len(data), 1)
        self.assertGreater(data[0]["overdue_days"], 0)
        self.assertEqual(summary["Прострочено"], 240)

    def test_the_act_variant_lists_the_waybills_paid_by_the_sender(self):
        self.created(self.shipment(), payer="sender")
        data, summary = self.run_report(variant="act_shipments")
        self.assertEqual(len(data), 1)
        self.assertGreater(summary["Вартість для акта НП"], 0)

    def test_the_draft_of_the_receipt_of_services_for_the_act(self):
        """М5: the delivery cost for our account comes with the act — a draft «Прибуткова накладна» with the item of expenses (ЕН-4)."""
        from beeone_app.sales.report.delivery_cash_on_delivery_report import delivery_cash_on_delivery_report as report

        from beeone_app.tests.factories.products import make_item

        make_item(vat_rate=self.vat20, item_type="service")
        a, b = self.created(self.shipment(), payer="sender"), self.created(self.shipment(), payer="sender")
        total = round(sum(frappe.db.get_value(k.WAYBILL, w.name, "estimated_cost") for w in (a, b)), 2)
        result = report.create_purchase_receipt_draft(self.org, k.PROVIDER_NP, [a.name, b.name])
        draft = frappe.get_doc("Purchase Receipt", result["document"])
        self.assertEqual((draft.docstatus, draft.counterparty, draft.contract), (0, self.np_counterparty, self.np_contract))
        self.assertEqual(result["amount"], total)
        row = draft.expenses[0]
        self.assertEqual((row.income_expense_item, row.total), (frappe.db.get_value(k.SETTING, self.setting, "delivery_expense_item"), total))
        self.assertIn(a.number, draft.comment)
        self.assertIn(b.number, draft.comment)
