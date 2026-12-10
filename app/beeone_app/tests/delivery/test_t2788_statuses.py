# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2788: the statuses of the waybills — the scenarios of the emulator, the map of the codes, the transitions, the order.

Source of truth: docs/доставка/експрес-накладна.md («Стани», «Відповідність статусів НП», А5, «Вплив на замовлення покупця»),
docs/доставка/емулятор-нової-пошти.md («Сценарії статусів»).
"""

from unittest import mock

import frappe

from beeone_app.delivery import constants as k
from beeone_app.delivery import emulator, orders, statuses, waybill
from beeone_app.tests.delivery.harness import DeliveryCase


def codes(doc):
    return [e.provider_status_code for e in frappe.get_doc(k.WAYBILL, doc.name).events if e.event == "status" and e.provider_status_code]


class TestScenarios(DeliveryCase):
    def walk(self, number_digit, steps, cod=False):
        """A waybill whose number ends with the digit; the states after each of the polls."""
        doc = self.created(cod=cod)
        # the number of the emulator is a counter: force the scenario of the digit instead
        emulator.force_scenario(doc.number, {0: "success", 6: "stuck", 7: "refusal", 8: "failed_attempt", 9: "deleted"}[number_digit])
        seen = []
        for _step in range(steps):
            emulator.advance(1)
            statuses.refresh([doc.name])
            seen.append(frappe.db.get_value(k.WAYBILL, doc.name, "state"))
        return doc, seen

    def test_the_scenario_follows_the_last_digit_of_the_number(self):
        self.assertEqual(emulator.scenario_of("20450000000001"), "success")
        self.assertEqual(emulator.scenario_of("20450000000005"), "success")
        self.assertEqual([emulator.scenario_of(f"2045000000000{d}") for d in (6, 7, 8, 9)], ["stuck", "refusal", "failed_attempt", "deleted"])

    def test_success(self):
        doc, seen = self.walk(0, 4)
        self.assertEqual(seen, ["in_transit", "in_transit", "arrived", "received"])
        doc.reload()
        self.assertTrue(doc.received_at)
        self.assertTrue(doc.arrived_at)
        self.assertEqual(codes(doc), ["4", "5", "7", "9"])
        self.assertEqual(frappe.db.get_value(k.WAYBILL, doc.name, "provider_status_code"), "9")

    def test_stuck_in_the_office(self):
        doc, seen = self.walk(6, 6)
        self.assertEqual(seen[-1], "arrived")
        self.assertEqual(seen.count("arrived"), 4)

    def test_refusal_and_return(self):
        doc, seen = self.walk(7, 6)
        self.assertEqual(seen[2:], ["arrived", "refused", "returned", "returned"])

    def test_failed_attempt_sets_the_flag_and_keeps_the_state(self):
        doc, seen = self.walk(8, 2)
        doc.reload()
        self.assertTrue(doc.delivery_attempt_failed)
        self.assertEqual(seen, ["in_transit", "in_transit"])
        self.assertIn("111", codes(doc))

    def test_deleted_in_the_service(self):
        doc, seen = self.walk(9, 1)
        self.assertEqual(seen, ["cancelled"])

    def test_cash_on_delivery_gets_the_transfer_status_two_steps_later(self):
        # the service answers 11 («переказ видано») two steps after 9; a received waybill is not polled any more (docs А5),
        # so the sequence is read from the provider
        doc = self.created(cod=True)
        provider = emulator.EmulatorProvider(frappe.get_doc(k.SETTING, self.setting))
        answers = []
        for _step in range(7):
            answers.append(provider.statuses([{"number": doc.number}])[0]["code"])
            emulator.advance(1)
        self.assertEqual(answers, ["1", "4", "5", "7", "9", "9", "11"])
        plain = self.created(self.shipment())
        emulator.advance(0)
        self.assertEqual(emulator.EmulatorProvider._sequence(provider, plain.number, False), [1, 4, 5, 7, 9])

    def test_a_skipped_step_still_arrives_at_the_end(self):
        doc = self.created()
        emulator.advance(5)  # the service answers with the code 9 at once: created -> received
        statuses.refresh([doc.name])
        self.assertEqual(frappe.db.get_value(k.WAYBILL, doc.name, "state"), "received")


class TestCodesAndTransitions(DeliveryCase):
    def answer(self, doc, code, text="", **extra):
        doc = frappe.get_doc(k.WAYBILL, doc.name)
        return statuses.apply_status(doc, {"number": doc.number, "code": str(code), "text": text or f"Статус {code}", **extra})

    def test_the_map_of_the_codes(self):
        expected = {"1": "created", "2": "cancelled", "4": "in_transit", "41": "in_transit", "5": "in_transit", "6": "in_transit", "7": "arrived", "8": "arrived",
                    "9": "received", "10": "received", "11": "received", "12": "in_transit", "101": "in_transit", "102": "refused", "103": "refused",
                    "105": "refused", "106": "returned"}
        for code, state in expected.items():
            self.assertEqual(k.STATUS_MAP[code], state, code)
        for code in ("3", "104", "111", "112"):
            self.assertIsNone(k.STATUS_MAP[code], code)

    def test_an_outdated_status_is_ignored_with_a_note(self):
        doc = self.created()
        self.answer(doc, 4)
        self.answer(doc, 7)
        self.assertFalse(self.answer(doc, 5))  # back to «in transit» after «arrived»
        doc.reload()
        self.assertEqual(doc.state, "arrived")
        self.assertIn("Проігноровано застарілий статус 5", [e.text for e in doc.events])

    def test_a_waybill_may_jump_to_a_refusal_or_a_return(self):
        for code, state in ((102, "refused"), (106, "returned")):
            doc = self.created(self.shipment())
            self.answer(doc, code)
            self.assertEqual(frappe.db.get_value(k.WAYBILL, doc.name, "state"), state)

    def test_a_received_waybill_never_goes_back(self):
        doc = self.created()
        self.answer(doc, 9)
        self.answer(doc, 4)
        self.assertEqual(frappe.db.get_value(k.WAYBILL, doc.name, "state"), "received")

    def test_an_unknown_code_changes_nothing_and_tells_the_admins_once(self):
        doc = self.created()
        with mock.patch("beeone_app.delivery.statuses.notify_admins") as notify:
            self.answer(doc, 777, "Щось нове")
            self.answer(doc, 777, "Щось нове")
        doc.reload()
        self.assertEqual(doc.state, "created")
        self.assertIn("Невідомий статус НП 777: Щось нове", [e.text for e in doc.events])
        notify.assert_called_once()

    def test_code_3_is_an_error_of_the_number(self):
        doc = self.created()
        self.answer(doc, 3)
        doc.reload()
        self.assertEqual(doc.state, "created")
        self.assertEqual(doc.events[-1].event, "error")

    def test_code_112_moves_the_planned_date(self):
        doc = self.created()
        self.answer(doc, 112, scheduled_delivery_date="2026-12-31")
        self.assertEqual(str(frappe.db.get_value(k.WAYBILL, doc.name, "scheduled_delivery_date")), "2026-12-31")

    def test_final_states_are_not_polled_after_30_days(self):
        doc = self.created()
        self.answer(doc, 102)
        frappe.db.set_value(k.WAYBILL, doc.name, "last_status_at", frappe.utils.add_days(frappe.utils.now_datetime(), -31), update_modified=False)
        with mock.patch.object(emulator.EmulatorProvider, "statuses", return_value=[]) as ask:
            statuses.refresh([doc.name])
        ask.assert_not_called()

    def test_the_polling_of_more_than_100_goes_in_batches(self):
        docs = [self.created(self.shipment()).name for _i in range(3)]
        with mock.patch.dict(k.LIMITS, {"statuses_batch": 2}), mock.patch.object(emulator.EmulatorProvider, "statuses", wraps=None, return_value=[]) as ask:
            statuses.refresh(docs)
        self.assertEqual(ask.call_count, 2)

    def test_the_polling_writes_the_time_and_respects_the_switch(self):
        doc = self.created()
        statuses.refresh(setting=self.setting)
        self.assertTrue(frappe.db.get_value(k.SETTING, self.setting, "statuses_synced_at"))
        frappe.db.set_value(k.SETTING, self.setting, "poll_statuses", 0)
        with mock.patch.object(statuses, "refresh") as refresh:
            statuses.poll_all()
        self.assertNotIn(self.setting, [call.kwargs.get("setting") for call in refresh.call_args_list])

    def test_an_authorisation_error_stops_the_polling_of_the_setting(self):
        self.created()
        error = emulator.ProviderError(emulator.__dict__.get("ERR_KEY") or __import__("beeone_app.delivery.providers", fromlist=["ERR_KEY"]).ERR_KEY)
        with mock.patch.object(emulator.EmulatorProvider, "statuses", side_effect=error), mock.patch("beeone_app.delivery.statuses.notify_admins") as notify:
            result = statuses.refresh(setting=self.setting)
        self.assertFalse(result["ok"])
        self.assertEqual(frappe.db.get_value(k.SETTING, self.setting, "poll_statuses"), 0)
        notify.assert_called_once()


class TestOrderDeliveryState(DeliveryCase):
    def test_the_rule_of_the_state_of_the_order(self):
        rule = orders.delivery_state
        self.assertEqual(rule([]), "no_waybill")
        self.assertEqual(rule(["cancelled"]), "no_waybill")
        self.assertEqual(rule(["draft", "created"]), "created")
        self.assertEqual(rule(["created", "in_transit", "received"]), "created")
        self.assertEqual(rule(["in_transit", "arrived"]), "in_transit")
        self.assertEqual(rule(["arrived", "received"]), "arrived")
        self.assertEqual(rule(["received", "received", "cancelled"]), "received")
        self.assertEqual(rule(["received", "refused"]), "refused")
        self.assertEqual(rule(["returned", "returned"]), "returned")

    def test_the_state_follows_the_waybills(self):
        shipment = self.shipment(qty=4)
        order = self.order()
        frappe.db.set_value("Sales Shipment", shipment.name, "customer_order", order.name)
        self.assertEqual(frappe.db.get_value("Customer Order", order.name, "delivery_state") or "no_waybill", "no_waybill")
        doc = self.draft(shipment)
        self.assertEqual(frappe.db.get_value("Customer Order", order.name, "delivery_state"), "created")
        waybill.create_in_provider(doc.name)
        emulator.advance(1)
        statuses.refresh([doc.name])
        self.assertEqual(frappe.db.get_value("Customer Order", order.name, "delivery_state"), "in_transit")
        doc.reload()
        emulator.force_scenario(doc.number, "refusal")
        emulator.advance(3)
        statuses.refresh([doc.name])
        self.assertEqual(frappe.db.get_value("Customer Order", order.name, "delivery_state"), "refused")
        comments = frappe.get_all("Comment", filters={"reference_doctype": "Customer Order", "reference_name": order.name}, pluck="content")
        self.assertTrue(any("відмова одержувача" in c for c in comments))

    def test_a_refusal_notifies_the_responsible(self):
        doc = self.created()
        emulator.force_scenario(doc.number, "refusal")
        with mock.patch("beeone_app.delivery.statuses.notify") as notify:
            emulator.advance(4)
            statuses.refresh([doc.name])
        self.assertTrue(notify.called)
        self.assertIn("відмова", notify.call_args[0][1])

    def test_the_return_from_the_customer_on_a_waybill(self):
        shipment = self.shipment(qty=4)
        doc = self.created(shipment)
        emulator.force_scenario(doc.number, "refusal")
        emulator.advance(4)
        statuses.refresh([doc.name])
        self.assertEqual(frappe.db.get_value(k.WAYBILL, doc.name, "state"), "refused")
        result = orders.create_customer_return(doc.name)
        self.assertTrue(result["ok"], result)
        ret = frappe.get_doc("Customer Return", result["customer_return"])
        self.assertEqual((ret.docstatus, ret.base_shipment), (0, shipment.name))
        self.assertEqual([(r.item, r.qty) for r in ret.inventory], [(self.item_w.name, 4)])
        self.assertEqual(frappe.db.get_value(k.WAYBILL, doc.name, "customer_return"), ret.name)
        again = orders.create_customer_return(doc.name)
        self.assertFalse(again["ok"])
        self.assertIn(ret.name, again["message"])

    def test_no_return_for_a_waybill_in_transit(self):
        doc = self.created()
        self.assertFalse(orders.create_customer_return(doc.name)["ok"])

    def test_the_return_of_the_service_for_a_refused_waybill(self):
        doc = self.created()
        emulator.force_scenario(doc.number, "refusal")
        emulator.advance(4)
        statuses.refresh([doc.name])
        result = waybill.create_return(doc.name)
        self.assertTrue(result["ok"], result)
        doc.reload()
        self.assertEqual(doc.state, "returned")
        self.assertTrue(doc.return_number.startswith("2045000009"))
