# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2788: the express waybill on the emulator — creation on a shipment and an order, the states, the label, the commands.

Source of truth: docs/доставка/експрес-накладна.md (А1…А7, «Перевірки», «Команди»), docs/доставка/емулятор-нової-пошти.md.
"""

from unittest import mock

import frappe

from beeone_app.delivery import constants as k
from beeone_app.delivery import directories, emulator, providers, waybill
from beeone_app.delivery.providers import ProviderError
from beeone_app.tests.delivery.harness import DeliveryCase


class TestWaybillOnBase(DeliveryCase):
    def test_draft_on_shipment_fills_header_items_weight_and_cost(self):
        shipment = self.shipment(qty=2, price=100)
        doc = waybill.build_from_base(k.SHIPMENT, shipment.name, setting=self.setting)
        self.assertEqual((doc.state, doc.sales_shipment, doc.base_doctype, doc.base_name), ("draft", shipment.name, k.SHIPMENT, shipment.name))
        self.assertEqual(doc.counterparty, self.customer)
        self.assertEqual(doc.contract, self.customer_contract)
        self.assertEqual([(i.item, i.qty, i.base_row) for i in doc.items], [(self.item_w.name, 2, shipment.inventory[0].name)])
        self.assertEqual(doc.weight, 1.4)  # 0.7 kg × 2
        self.assertEqual(doc.seats_amount, 1)
        self.assertEqual(doc.declared_cost, 240)  # the amount of the shipment with VAT
        self.assertFalse(doc.cod_enabled)
        self.assertTrue(doc.emulated)

    def test_waybill_on_a_customer_order(self):
        order = self.order()
        doc = waybill.build_from_base(k.ORDER, order.name, setting=self.setting)
        self.assertEqual((doc.customer_order, doc.sales_shipment, doc.base_doctype), (order.name, None, k.ORDER))
        self.assertTrue(doc.items)
        doc.update({"recipient_last_name": "Тестенко", "recipient_first_name": "Іван", "recipient_phone": "0671234567",
                    "recipient_city": self.lviv, "recipient_warehouse": self.office})
        doc.insert(ignore_permissions=True)
        self.assertEqual(doc.recipient_phone, "380671234567")
        self.assertTrue(waybill.create_in_provider(doc.name)["ok"])

    def test_only_a_posted_sale_shipment_can_be_a_base(self):
        draft = self.shipment(post=False)
        with self.assertRaisesRegex(frappe.ValidationError, "лише за проведеним відвантаженням"):
            waybill.build_from_base(k.SHIPMENT, draft.name, setting=self.setting)

    def test_a_cancelled_order_is_refused(self):
        order = self.order()
        state = frappe.get_doc({"doctype": "Customer Order State", "code": "ЕН-СК", "title": "Скасоване (ЕН)", "state_group": "canceled"}).insert(ignore_permissions=True)
        frappe.db.set_value("Customer Order", order.name, "order_state", state.name)
        with self.assertRaisesRegex(frappe.ValidationError, "Замовлення скасоване"):
            waybill.build_from_base(k.ORDER, order.name, setting=self.setting)

    def test_several_waybills_on_one_base_and_the_excess_control(self):
        shipment = self.shipment(qty=10)
        first = self.draft(shipment)
        first.items[0].qty = 6
        first.save()
        second = waybill.build_from_base(k.SHIPMENT, shipment.name, setting=self.setting)
        self.assertEqual(second.items[0].qty, 4)  # the rest, the 6 of the first waybill is taken
        second.update({"recipient_last_name": "Тестенко", "recipient_first_name": "Іван", "recipient_phone": "380671234567"})
        second.items[0].qty = 5
        with self.assertRaisesRegex(frappe.ValidationError, "перевищує невідправлену"):
            second.insert(ignore_permissions=True)

    def test_a_cancelled_waybill_does_not_count_for_the_control(self):
        shipment = self.shipment(qty=10)
        first = self.draft(shipment)
        waybill.cancel_draft(first.name)
        again = waybill.build_from_base(k.SHIPMENT, shipment.name, setting=self.setting)
        self.assertEqual(again.items[0].qty, 10)

    def test_no_setting_no_waybill(self):
        other = self.non_payer
        shipment = self.shipment()
        frappe.db.set_value("Sales Shipment", shipment.name, "organization", other)
        with self.assertRaisesRegex(frappe.ValidationError, "служба доставки не налаштована"):
            waybill.build_from_base(k.SHIPMENT, shipment.name)


class TestCreateInProvider(DeliveryCase):
    def test_create_gives_number_ref_cost_date_and_event(self):
        doc = self.created()
        self.assertEqual(doc.state, "created")
        self.assertTrue(doc.number.startswith(emulator.k.EMULATOR_PREFIX))
        self.assertEqual(len(doc.number), 14)
        self.assertTrue(doc.provider_ref)
        self.assertGreater(doc.estimated_cost, 0)
        self.assertTrue(doc.scheduled_delivery_date)
        self.assertEqual([e.event for e in doc.events], ["created"])
        self.assertEqual(doc.events[0].provider_status_code, "1")

    def test_second_creation_is_refused(self):
        doc = self.created()
        outcome = waybill.create_in_provider(doc.name)
        self.assertFalse(outcome["ok"])
        self.assertIn(doc.number, outcome["message"])

    def test_numbers_do_not_repeat(self):
        numbers = {self.created(self.shipment()).number for _i in range(3)}
        self.assertEqual(len(numbers), 3)

    def test_the_recipient_is_remembered_with_the_last_office(self):
        doc = self.created()
        recipient = frappe.get_doc(k.RECIPIENT, doc.recipient)
        self.assertEqual((recipient.last_city, recipient.last_warehouse), (self.lviv, self.office))
        self.assertTrue(recipient.provider_recipient_ref)
        self.assertEqual(recipient.phone, "380671234567")
        # the next draft of the same buyer gets the last office
        again = waybill.build_from_base(k.SHIPMENT, self.shipment().name, setting=self.setting)
        # the key of the recipient is the counterparty and the phone: the phone of the card is empty here, so it is the same recipient only with it
        frappe.db.set_value("Counterparty", self.customer, "main_phone", "0671234567")
        again = waybill.build_from_base(k.SHIPMENT, self.shipment().name, setting=self.setting)
        self.assertEqual((again.recipient_city, again.recipient_warehouse), (self.lviv, self.office))

    def test_the_closed_office_of_the_recipient_is_not_proposed(self):
        doc = self.created()
        frappe.db.set_value("Counterparty", self.customer, "main_phone", "0671234567")
        frappe.db.set_value(k.WAREHOUSE, self.office, "is_active", 0)
        again = waybill.build_from_base(k.SHIPMENT, self.shipment().name, setting=self.setting)
        self.assertFalse(again.recipient_warehouse)

    def test_the_errors_keep_the_draft_and_the_text(self):
        for values, text in (
            ({"recipient_first_name": ""}, "Вкажіть одержувача"),
            ({"recipient_warehouse": None}, "Вкажіть відділення одержувача"),
            ({"declared_cost": 0.5}, "не менше 1 грн"),
        ):
            doc = self.draft(self.shipment())
            doc.update(values)
            doc.save()
            outcome = waybill.create_in_provider(doc.name)
            self.assertFalse(outcome["ok"])
            self.assertIn(text, outcome["message"])
            doc.reload()
            self.assertEqual((doc.state, doc.number), ("draft", None))
            self.assertIn(text, doc.last_error)
            self.assertEqual(doc.events[-1].event, "error")

    def test_the_service_refuses_a_bad_phone_with_the_human_text(self):
        doc = self.draft(self.shipment())
        frappe.db.set_value(k.WAYBILL, doc.name, "recipient_phone", "12345")
        doc.reload()
        outcome = waybill.create_in_provider(doc.name)
        self.assertFalse(outcome["ok"])
        self.assertIn("Телефон одержувача відхилено", outcome["message"])

    def test_the_closed_office_is_refused(self):
        doc = self.draft(self.shipment())
        frappe.db.set_value(k.WAREHOUSE, self.office, "is_active", 0)
        outcome = waybill.create_in_provider(doc.name)
        self.assertFalse(outcome["ok"])
        self.assertIn("закрите", outcome["message"])

    def test_the_weight_limits_of_the_office_and_the_parcel(self):
        doc = self.draft(self.shipment())
        doc.seats[0].weight = 31
        doc.save()
        self.assertIn("Великогабаритний", waybill.create_in_provider(doc.name)["message"])
        doc.reload()
        doc.seats[0].weight = 5
        doc.seats[0].length = 0
        doc.save()
        self.assertIn("Не вказано вагу/габарити місця 1", waybill.create_in_provider(doc.name)["message"])

    def test_a_timeout_looks_for_the_waybill_before_a_second_try(self):
        doc = self.draft(self.shipment())
        found = {"ref": "ref-1", "number": "20450000000099"}
        with mock.patch.object(emulator.EmulatorProvider, "create", side_effect=ProviderError("timeout", retryable=True)), \
                mock.patch.object(emulator.EmulatorProvider, "find_existing", return_value=found) as lookup:
            outcome = waybill.create_in_provider(doc.name)
        self.assertTrue(outcome["ok"])
        lookup.assert_called_once()
        self.assertEqual(frappe.db.get_value(k.WAYBILL, doc.name, "number"), "20450000000099")

    def test_the_fields_are_locked_after_the_creation(self):
        doc = self.created()
        doc.recipient_phone = "380501112233"
        with self.assertRaisesRegex(frappe.ValidationError, "Змінити в НП"):
            doc.save()
        doc.reload()
        doc.comment = "лише коментар"
        doc.save()

    def test_update_in_provider_while_it_is_allowed(self):
        doc = self.created()
        frappe.db.set_value(k.WAYBILL, doc.name, "description", "Нові товари")
        self.assertTrue(waybill.update_in_provider(doc.name)["ok"])
        self.assertEqual(frappe.get_doc(k.WAYBILL, doc.name).events[-1].event, "updated")
        emulator.advance(1)
        outcome = waybill.update_in_provider(doc.name)
        self.assertFalse(outcome["ok"])

    def test_estimate_is_a_hint(self):
        doc = self.draft(self.shipment())
        result = waybill.estimate(doc.name)
        self.assertTrue(result["ok"])
        self.assertEqual(result["cost"], round(50 + 8 * 1.4 + 0.01 * 240))
        self.assertEqual(frappe.db.get_value(k.WAYBILL, doc.name, "estimated_cost"), result["cost"])


class TestCancelAndLabels(DeliveryCase):
    def test_cancel_a_draft_calls_nothing(self):
        doc = self.draft(self.shipment())
        with mock.patch.object(emulator.EmulatorProvider, "delete") as delete:
            self.assertTrue(waybill.cancel_draft(doc.name)["ok"])
        delete.assert_not_called()
        self.assertEqual(frappe.db.get_value(k.WAYBILL, doc.name, "state"), "cancelled")

    def test_cancel_in_provider_before_the_shipment_leaves(self):
        doc = self.created()
        self.assertTrue(waybill.cancel_in_provider(doc.name)["ok"])
        doc.reload()
        self.assertEqual(doc.state, "cancelled")
        self.assertTrue(doc.number)  # stays for the history
        self.assertEqual(doc.events[-1].event, "cancelled")

    def test_cancel_after_the_shipment_left_is_refused(self):
        doc = self.created()
        emulator.advance(1)
        outcome = waybill.cancel_in_provider(doc.name)
        self.assertFalse(outcome["ok"])
        self.assertIn("Скасувати можна лише до передачі відправлення", outcome["message"])
        self.assertEqual(frappe.db.get_value(k.WAYBILL, doc.name, "state"), "created")

    def test_labels_a4_and_100x100_are_pdf_and_logged(self):
        doc = self.created()
        for fmt in ("a4", "100x100"):
            result = waybill.print_labels([doc.name], fmt)
            self.assertTrue(result["ok"])
            self.assertTrue(result["content"].startswith(b"%PDF"), fmt)
            self.assertIn(b"DEMO - NOT A VALID WAYBILL", result["content"])
            self.assertIn(doc.number.encode(), result["content"])
        events = [e.event for e in frappe.get_doc(k.WAYBILL, doc.name).events]
        self.assertEqual(events.count("label_printed"), 2)

    def test_a_draft_has_no_label(self):
        doc = self.draft(self.shipment())
        self.assertFalse(waybill.print_labels([doc.name], "a4")["ok"])

    def test_one_pdf_for_several_waybills_and_the_limit_of_50(self):
        docs = [self.created(self.shipment()).name for _i in range(3)]
        result = waybill.print_labels(docs, "a4")
        self.assertEqual(result["count"], 3)
        with mock.patch.dict(k.LIMITS, {"label_batch_max": 2}):
            self.assertIn("не більше 2", waybill.print_labels(docs, "a4")["message"])

    def test_copy_makes_a_clean_draft(self):
        doc = self.created()
        waybill.cancel_in_provider(doc.name)
        copy = waybill.copy_waybill(doc.name)
        copy.insert(ignore_permissions=True)
        self.assertEqual((copy.state, copy.number, copy.provider_ref, copy.registry), ("draft", None, None, None))
        self.assertEqual(copy.recipient_last_name, doc.recipient_last_name)


class TestNoNetwork(DeliveryCase):
    """docs/доставка/емулятор-нової-пошти.md, «Жорстка заборона» and the group «Мережа» of the tests."""

    def test_the_emulator_flow_never_touches_the_network(self):
        import requests

        with mock.patch.object(requests, "post", side_effect=AssertionError("network call")), \
                mock.patch.object(requests, "get", side_effect=AssertionError("network call")):
            doc = self.created(cod=False)
            waybill.print_labels([doc.name], "a4")
            from beeone_app.delivery import statuses

            statuses.refresh([doc.name])
            directories.refresh(self.setting)

    def test_the_real_implementation_is_not_created_on_a_test_site(self):
        live = frappe.get_doc(k.SETTING, self.setting)
        live.mode = "live"
        with self.assertRaisesRegex(ProviderError, "Мережевий виклик до НП"):
            providers.get_provider(live)

    def test_the_transport_refuses_any_call(self):
        from beeone_app.delivery import nova_poshta

        with self.assertRaisesRegex(ProviderError, "Мережевий виклик до НП"):
            nova_poshta.Transport("key").call("Address", "getCities")

    def test_the_demo_site_is_closed_to_the_network(self):
        # not a test, but the demo site: the network stays closed
        frappe.flags.in_test = False
        try:
            with mock.patch("frappe.beeone.demo_mode.enabled", return_value=True):
                self.assertFalse(providers.network_allowed())
            with mock.patch("frappe.beeone.demo_mode.enabled", return_value=False):
                self.assertTrue(providers.network_allowed())
        finally:
            frappe.flags.in_test = True
