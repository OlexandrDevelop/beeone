# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2788: the workplace «Відправки» — the list «До відправки», the mass creation, the mass printing, the registry, the statuses, the rights.

Source of truth: docs/доставка/робоче-місце-відправки.md.
"""

from unittest import mock

import frappe
from frappe.utils import add_days, nowdate

from beeone_app.delivery import constants as k
from beeone_app.delivery import emulator, registry, statuses, waybill, workplace
from beeone_app.tests.delivery.harness import DeliveryCase


class WorkplaceCase(DeliveryCase):
    def setUp(self):
        super().setUp()
        self.args = {"organization": self.org, "date_from": "2026-11-01", "date_to": nowdate()}
        # a recipient with a phone and an office, so that the shipments are complete
        frappe.db.set_value("Counterparty", self.customer, {"main_phone": "0671234567", "full_name": "Тестенко Іван Петрович"})
        self.known = waybill.find_recipient(k.PROVIDER_NP, self.customer, "380671234567", "Тестенко")
        if not self.known:
            self.known = frappe.get_doc({"doctype": k.RECIPIENT, "provider": k.PROVIDER_NP, "counterparty": self.customer, "recipient_key": waybill.recipient_key(self.customer, "380671234567"),
                            "last_name": "Тестенко", "first_name": "Іван", "phone": "380671234567", "last_city": self.lviv, "last_warehouse": self.office}).insert(ignore_permissions=True)

    def shipments_to_send(self):
        return [r["shipment"] for r in workplace.to_send(self.args)["rows"]]


class TestToSend(WorkplaceCase):
    def test_the_posted_sale_shipments_without_a_waybill(self):
        a, b = self.shipment(), self.shipment()
        self.shipment(post=False)
        self.assertEqual(set(self.shipments_to_send()), {a.name, b.name})

    def test_a_shipment_with_an_active_waybill_leaves_the_list(self):
        a, b = self.shipment(), self.shipment()
        self.created(a)
        self.assertEqual(self.shipments_to_send(), [b.name])

    def test_a_cancelled_waybill_returns_the_shipment_and_a_refused_one_does_not(self):
        a, b = self.shipment(), self.shipment()
        first = self.created(a)
        waybill.cancel_in_provider(first.name)
        self.assertIn(a.name, self.shipments_to_send())
        second = self.created(b)
        emulator.force_scenario(second.number, "refusal")
        emulator.advance(4)
        statuses.refresh([second.name])
        self.assertNotIn(b.name, self.shipments_to_send())

    def test_not_needing_a_delivery_hides_the_shipment_and_back(self):
        a = self.shipment()
        workplace.mark_no_delivery([a.name])
        self.assertNotIn(a.name, self.shipments_to_send())
        workplace.mark_no_delivery([a.name], 0)
        self.assertIn(a.name, self.shipments_to_send())

    def test_the_row_has_the_data_of_the_recipient_and_the_marks(self):
        a = self.shipment(qty=2, price=100)
        row = next(r for r in workplace.to_send(self.args)["rows"] if r["shipment"] == a.name)
        self.assertEqual((row["phone"], row["city"], row["weight"], row["cod"], row["cod_amount"]), ("380671234567", "Львів", 1.4, True, 240))
        self.assertFalse(row["missing_data"])
        frappe.db.set_value(k.RECIPIENT, self.known.name, "last_warehouse", None)
        row = next(r for r in workplace.to_send(self.args)["rows"] if r["shipment"] == a.name)
        self.assertTrue(row["missing_data"])  # no office: the red row

    def test_the_period_and_the_filters(self):
        a = self.shipment()
        self.assertEqual(workplace.to_send({**self.args, "date_from": "2026-12-01", "date_to": nowdate()})["count"], 0)
        with self.assertRaisesRegex(frappe.ValidationError, "Кінець періоду раніше за початок"):
            workplace.to_send({**self.args, "date_from": nowdate(), "date_to": "2026-01-01"})
        with self.assertRaisesRegex(frappe.ValidationError, "92"):
            workplace.to_send({**self.args, "date_from": "2026-01-01", "date_to": nowdate()})
        self.assertEqual(self.shipments_to_send(), [a.name])
        self.assertEqual(workplace.to_send({**self.args, "counterparty": self.supplier})["count"], 0)

    def test_without_a_setting_the_page_says_so(self):
        frappe.db.set_value(k.SETTING, self.setting, "disabled", 1)
        state = workplace.get_state(self.args)
        self.assertIn("служба доставки не налаштована", state["message"])
        self.assertTrue(state["configure"])

    def test_the_option_switches_the_page_off(self):
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", "use_delivery", 0)
        clear_settings_cache()
        with self.assertRaisesRegex(frappe.ValidationError, "Доставка вимкнена"):
            workplace.get_state(self.args)


class TestBulkCreate(WorkplaceCase):
    def test_a_waybill_for_every_shipment_and_the_labels_in_one_file(self):
        shipments = [self.shipment().name for _i in range(3)]
        result = workplace.bulk_create(shipments)
        self.assertEqual((result["created"], result["failed"]), (3, 0))
        self.assertTrue(all(r["number"].startswith("204500") for r in result["rows"]))
        waybills = [r["waybill"] for r in result["rows"]]
        self.assertEqual({frappe.db.get_value(k.WAYBILL, w, "state") for w in waybills}, {"created"})
        self.assertEqual(self.shipments_to_send(), [])  # they left the first tab
        pdf = waybill.print_labels(waybills, "100x100")
        self.assertTrue(pdf["content"].startswith(b"%PDF"))
        self.assertEqual(pdf["count"], 3)
        for name in waybills:
            self.assertIn("label_printed", [e.event for e in frappe.get_doc(k.WAYBILL, name).events])

    def test_one_failure_does_not_stop_the_others(self):
        good, bad, good2 = self.shipment(), self.shipment(), self.shipment()
        # the buyer of `bad` has no recipient data: the office is not known
        frappe.db.delete(k.RECIPIENT, {"counterparty": self.customer})
        other = self.contract(self.org, self.customer, kind="with_customer")
        result = workplace.bulk_create([good.name, bad.name, good2.name])
        self.assertEqual(result["created"] + result["failed"], 3)
        self.assertEqual(result["failed"], 3)  # no office for anybody: three reasons, none is an exception
        for row in result["rows"]:
            self.assertIn("відділення", row["reason"])
        # the drafts stay for a correction
        self.assertEqual(frappe.db.count(k.WAYBILL, {"state": "draft"}), 3)

    def test_the_mix_of_good_and_bad_shipments(self):
        good = self.shipment()
        other_customer = self.make_customer_without_data()
        bad = self.shipment(customer=other_customer[0], contract=other_customer[1])
        result = workplace.bulk_create([good.name, bad.name])
        by_shipment = {r["shipment"]: r for r in result["rows"]}
        self.assertTrue(by_shipment[good.name]["ok"])
        self.assertFalse(by_shipment[bad.name]["ok"])
        self.assertEqual((result["created"], result["failed"]), (1, 1))

    def make_customer_without_data(self):
        from beeone_app.tests.factories.counterparties import make_counterparty

        customer = make_counterparty(is_customer=1).name
        return customer, self.contract(self.org, customer, kind="with_customer")

    def test_drafts_only_does_not_call_the_service(self):
        a = self.shipment()
        with mock.patch.object(emulator.EmulatorProvider, "create") as create:
            result = workplace.bulk_create([a.name], as_drafts=1)
        create.assert_not_called()
        self.assertEqual(frappe.db.get_value(k.WAYBILL, result["rows"][0]["waybill"], "state"), "draft")

    def test_the_cod_flag_per_shipment(self):
        a, b = self.shipment(), self.shipment()
        result = workplace.bulk_create([a.name, b.name], cod=[a.name])
        flags = {r["shipment"]: frappe.db.get_value(k.WAYBILL, r["waybill"], "cod_enabled") for r in result["rows"]}
        self.assertEqual(flags, {a.name: 1, b.name: 0})

    def test_the_limit_of_100_shipments(self):
        with self.assertRaisesRegex(frappe.ValidationError, "не більше 100"):
            workplace.bulk_create([f"X{i}" for i in range(101)])


class TestRegistry(WorkplaceCase):
    def waybills(self, count=3):
        return [self.created(self.shipment()).name for _i in range(count)]

    def test_a_registry_of_the_selected_waybills(self):
        names = self.waybills(3)
        result = workplace.build_registry(names)
        self.assertTrue(result["ok"])
        doc = frappe.get_doc(k.REGISTRY, result["registries"][0])
        self.assertEqual((doc.state, doc.waybills_count, doc.number.startswith("EMU-")), ("created", 3, True))
        self.assertEqual(doc.seats_count, 3)
        self.assertEqual({frappe.db.get_value(k.WAYBILL, n, "registry") for n in names}, {doc.name})
        self.assertIn("registry", [e.event for e in frappe.get_doc(k.WAYBILL, names[0]).events])

    def test_a_waybill_is_in_one_registry_and_cancelled_ones_are_not_added(self):
        names = self.waybills(2)
        workplace.build_registry(names[:1])
        again = workplace.build_registry(names)
        self.assertEqual(len(again["skipped"]), 1)
        self.assertIn("уже в реєстрі", again["skipped"][0]["reason"])
        waybill.cancel_in_provider(names[1])
        third = workplace.build_registry([names[1]])
        self.assertFalse(third["ok"])
        self.assertIn("Скасована", third["skipped"][0]["reason"])

    def test_the_add_to_an_open_registry_and_remove_and_delete(self):
        names = self.waybills(3)
        first = workplace.build_registry(names[:2])["registries"][0]
        workplace.build_registry(names[2:], first)
        self.assertEqual(frappe.db.get_value(k.REGISTRY, first, "waybills_count"), 3)
        self.assertTrue(registry.remove(first, names[0])["ok"])
        self.assertEqual((frappe.db.get_value(k.REGISTRY, first, "waybills_count"), frappe.db.get_value(k.WAYBILL, names[0], "registry")), (2, None))
        self.assertEqual(frappe.db.get_value(k.WAYBILL, names[0], "state"), "created")  # the waybill itself stays
        self.assertTrue(registry.delete_registry(first)["ok"])
        self.assertEqual(frappe.db.get_value(k.REGISTRY, first, "state"), "deleted")
        self.assertEqual({frappe.db.get_value(k.WAYBILL, n, "registry") for n in names}, {None})

    def test_a_handed_registry_is_closed(self):
        names = self.waybills(2)
        first = workplace.build_registry(names[:1])["registries"][0]
        registry.mark_handed_over(first)
        with self.assertRaisesRegex(frappe.ValidationError, "Реєстр передано кур'єру"):
            registry.remove(first, names[0])
        self.assertFalse(workplace.build_registry(names[1:], first)["ok"])
        self.assertFalse(waybill.update_in_provider(names[0])["ok"])

    def test_more_than_100_are_split_into_several_registries(self):
        names = self.waybills(3)
        with mock.patch.dict(k.LIMITS, {"registry_max": 2}):
            result = workplace.build_registry(names)
        self.assertEqual(len(result["registries"]), 2)
        self.assertEqual([frappe.db.get_value(k.REGISTRY, r, "waybills_count") for r in result["registries"]], [2, 1])

    def test_the_registry_becomes_handed_when_every_waybill_is_on_the_way(self):
        names = self.waybills(2)
        reg = workplace.build_registry(names)["registries"][0]
        emulator.advance(1)
        statuses.refresh(names)
        self.assertEqual(frappe.db.get_value(k.REGISTRY, reg, "state"), "handed_over")

    def test_cancelling_a_waybill_takes_it_out_of_its_registry(self):
        names = self.waybills(2)
        reg = workplace.build_registry(names)["registries"][0]
        waybill.cancel_in_provider(names[0])
        self.assertEqual(frappe.db.get_value(k.REGISTRY, reg, "waybills_count"), 1)

    def test_the_print_url_of_the_registry(self):
        reg = workplace.build_registry(self.waybills(1))["registries"][0]
        self.assertIn("emulator://registry/", registry.print_url(reg))


class TestWaybillsTab(WorkplaceCase):
    def test_the_list_with_the_status_columns_and_the_totals(self):
        a = self.created(self.shipment(), cod=True)
        b = self.created(self.shipment())
        state = workplace.get_state(self.args)
        rows = {r["name"]: r for r in state["waybills"]["rows"]}
        self.assertEqual((rows[a.name]["state"], rows[a.name]["provider_status_code"], rows[a.name]["recipient"]), ("created", "1", "Тестенко Іван"))
        self.assertEqual(rows[a.name]["city"], "Львів")
        totals = state["waybills"]["totals"]
        self.assertEqual((totals["count"], totals["cod_pending"]), (2, 240))
        self.assertGreater(totals["estimated"], 0)

    def test_the_quick_filters(self):
        stuck = self.created(self.shipment())
        refused = self.created(self.shipment())
        plain = self.created(self.shipment())
        emulator.force_scenario(stuck.number, "stuck")
        emulator.force_scenario(refused.number, "refusal")
        emulator.advance(4)
        statuses.refresh([stuck.name, refused.name])
        frappe.db.set_value(k.WAYBILL, stuck.name, "arrived_at", add_days(frappe.utils.now_datetime(), -4), update_modified=False)
        by = lambda quick: {r["name"] for r in workplace.waybills({**self.args, "quick": quick})["rows"]}
        self.assertEqual(by("stuck"), {stuck.name})
        self.assertEqual(by("refused"), {refused.name})
        self.assertEqual(by("no_registry"), {plain.name})
        row = next(r for r in workplace.waybills(self.args)["rows"] if r["name"] == stuck.name)
        self.assertEqual((row["days_at_warehouse"], row["stuck"]), (4, True))
        self.assertEqual({r["name"] for r in workplace.waybills({**self.args, "states": ["refused"]})["rows"]}, {refused.name})

    def test_unpaid_cod_filter(self):
        doc = self.created(self.shipment(), cod=True)
        for _step in range(4):
            emulator.advance(1)
            statuses.refresh([doc.name])
        self.assertEqual({r["name"] for r in workplace.waybills({**self.args, "quick": "unpaid_cod"})["rows"]}, {doc.name})

    def test_refresh_without_a_selection_takes_every_active_one(self):
        a = self.created(self.shipment())
        emulator.advance(1)
        result = workplace.refresh_statuses(None, self.args)
        self.assertEqual((result["checked"], result["changed"]), (1, 1))
        self.assertEqual(frappe.db.get_value(k.WAYBILL, a.name, "state"), "in_transit")

    def test_the_warning_when_the_statuses_are_old(self):
        self.created(self.shipment())
        frappe.db.set_value(k.SETTING, self.setting, {"mode": "live", "statuses_synced_at": "2026-12-08 12:00:00"})
        with mock.patch("beeone_app.delivery.workplace.now_datetime", return_value=frappe.utils.get_datetime("2026-12-09 12:00:00")), \
                mock.patch("frappe.utils.now_datetime", return_value=frappe.utils.get_datetime("2026-12-09 12:00:00")):
            self.assertIn("Статуси не оновлювалися з", workplace.stale_warning(self.org) or "")

    def test_the_mass_commands_are_independent_per_waybill(self):
        a, b = self.created(self.shipment()).name, self.created(self.shipment()).name
        emulator.advance(1)  # both are in transit: the cancel is refused for both, no exception
        result = workplace.cancel_in_provider([a, b])
        self.assertEqual((result["done"], result["failed"]), (0, 2))

    def test_the_label_urls_are_split_by_50(self):
        urls = workplace.label_url([f"W{i}" for i in range(120)], "a4")["urls"]
        self.assertEqual(len(urls), 3)
        self.assertTrue(urls[0].startswith("/api/method/beeone_app.delivery.waybill.download_labels?names="))


class TestRights(WorkplaceCase):
    def test_a_sales_manager_sees_only_his_shipments(self):
        from beeone_app.sales.doctype.express_waybill import express_waybill as controller

        mine, theirs = self.shipment(), self.shipment()
        frappe.db.set_value("Sales Shipment", mine.name, "responsible", None)
        # the scope is applied by the server whatever the browser sends: nobody's shipment is shown to an employee without shipments
        with mock.patch.object(workplace, "_scope", return_value=["E-NOBODY"]):
            self.assertEqual(workplace.to_send({**self.args, "responsible": None})["count"], 0)
            self.assertEqual(workplace.waybills(self.args)["rows"], [])
        self.assertEqual(workplace.to_send(self.args)["count"], 2)
        with mock.patch.object(controller, "_own_only", return_value=True), mock.patch.object(controller, "_employees", return_value=[]):
            self.assertEqual(workplace._scope("someone@example.com"), ["-"])
            self.assertEqual(controller.permission_query_conditions("someone@example.com"), "1=0")
        with mock.patch.object(controller, "_own_only", return_value=True), mock.patch.object(controller, "_employees", return_value=["E-1"]):
            self.assertIn("`responsible` in ('E-1')", controller.permission_query_conditions("someone@example.com"))
        with mock.patch.object(controller, "_own_only", return_value=False):
            self.assertEqual(controller.permission_query_conditions("boss@example.com"), "")
            self.assertIsNone(workplace._scope("boss@example.com"))

    def test_the_commands_need_a_role(self):
        with self.assertRaises(frappe.PermissionError):
            workplace._need_roles("acc@example.com", roles=["Бухгалтер-обліковець"])
        workplace._need_roles("dm@example.com", roles=["Менеджер доставки"])
        workplace._need_roles("Administrator")
