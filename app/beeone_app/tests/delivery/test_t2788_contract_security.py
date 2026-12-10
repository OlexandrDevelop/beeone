# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2788: the contract of a provider (the same tests for the emulator and the real client over a fake transport), the secrets,
the setting, the migration of the new fields on a populated site.

Source of truth: docs/доставка/служба-доставки.md, docs/доставка/емулятор-нової-пошти.md («Тести»: «Контракт», «Безпека», «Міграція»).
"""

import json
from unittest import mock

import frappe

from beeone_app.delivery import constants as k
from beeone_app.delivery import emulator, install, nova_poshta, providers
from beeone_app.delivery.providers import ProviderError
from beeone_app.tests.delivery.harness import DeliveryCase


class FakeTransport(nova_poshta.Transport):
    """The transport of the real client in the tests: records the calls, answers like Nova Poshta, never touches the network."""

    calls = []
    answers = {}

    def call(self, model, method, properties=None, retry=False):
        FakeTransport.calls.append((model, method, properties or {}))
        answer = FakeTransport.answers.get((model, method))
        if isinstance(answer, Exception):
            raise answer
        return {"success": True, "data": answer(properties) if callable(answer) else (answer or [])}


class TestProviderContract(DeliveryCase):
    """The group «Контракт»: what the document and the workplace rely on holds for both implementations."""

    def real(self):
        setting = frappe.get_doc(k.SETTING, self.setting)
        provider = nova_poshta.NovaPoshtaProvider.__new__(nova_poshta.NovaPoshtaProvider)
        provider.setting, provider.key, provider.transport = setting, "SECRET-KEY-123", FakeTransport("SECRET-KEY-123")
        FakeTransport.calls = []
        return provider

    def test_both_implementations_are_registered_for_the_service(self):
        providers._load()
        self.assertIs(providers._IMPLEMENTATIONS[("emulator", k.PROVIDER_NP)], emulator.EmulatorProvider)
        self.assertIs(providers._IMPLEMENTATIONS[("live", k.PROVIDER_NP)], nova_poshta.NovaPoshtaProvider)
        self.assertIsInstance(providers.get_provider(self.setting), emulator.EmulatorProvider)

    def test_every_method_of_the_contract_is_implemented_by_both(self):
        methods = [name for name, value in vars(providers.DeliveryProvider).items() if callable(value) and not name.startswith("_")]
        for cls in (emulator.EmulatorProvider, nova_poshta.NovaPoshtaProvider):
            for name in methods:
                self.assertIsNot(getattr(cls, name), getattr(providers.DeliveryProvider, name), f"{cls.__name__}.{name} is the stub of the contract") if name not in ("find_existing", "can_change", "can_return") else None

    def test_the_emulator_answers_in_the_shape_of_the_contract(self):
        provider = providers.get_provider(self.setting)
        credentials = provider.check_credentials()
        self.assertEqual(credentials["senders"][0]["title"], "ФОП Демо Відправник")
        self.assertEqual(credentials["contacts"][0]["phone"], "380500000000")
        doc = self.draft(self.shipment())
        created = provider.create(doc)
        self.assertEqual(set(created), {"ref", "number", "estimated_cost", "scheduled_delivery_date"})
        self.assertEqual(set(provider.estimate(doc)), {"cost", "delivery_date"})
        self.assertEqual(provider.ensure_recipient({"recipient_key": "k1"}), provider.ensure_recipient({"recipient_key": "k1"}))  # idempotent

    def test_the_real_client_builds_the_requests_of_the_service(self):
        provider = self.real()
        FakeTransport.answers = {
            ("Counterparty", "getCounterparties"): [{"Ref": "s1", "Description": "ФОП Тест"}],
            ("Counterparty", "getCounterpartyContactPersons"): [{"Ref": "c1", "Description": "Тест", "Phones": "380501112233"}],
        }
        result = provider.check_credentials()
        self.assertEqual((result["senders"][0]["ref"], result["contacts"][0]["phone"]), ("s1", "380501112233"))
        self.assertEqual(FakeTransport.calls[0][2], {"CounterpartyProperty": "Sender", "Page": 1})

        doc = self.draft(self.shipment(), cod=True)
        doc.cod_form, doc.cod_payer = "money_transfer", "recipient"
        FakeTransport.answers = {("InternetDocument", "save"): [{"Ref": "r1", "IntDocNumber": "20400000000001", "CostOnSite": "75", "EstimatedDeliveryDate": "15.12.2026"}]}
        created = provider.create(doc)
        self.assertEqual((created["ref"], created["number"], created["estimated_cost"], created["scheduled_delivery_date"]), ("r1", "20400000000001", 75.0, "2026-12-15"))
        props = FakeTransport.calls[-1][2]
        self.assertEqual((props["PayerType"], props["PaymentMethod"], props["CargoType"], props["ServiceType"]), ("Recipient", "Cash", "Parcel", "WarehouseWarehouse"))
        self.assertEqual(props["BackwardDeliveryData"], [{"PayerType": "Recipient", "CargoType": "Money", "RedeliveryString": "240.0"}])
        self.assertEqual(props["OptionsSeat"][0]["weight"], 1.4)
        self.assertNotIn("AfterpaymentOnGoodsCost", props)
        doc.cod_form = "payment_control"
        provider.create(doc)
        props = FakeTransport.calls[-1][2]
        self.assertEqual(props["AfterpaymentOnGoodsCost"], 240.0)
        self.assertNotIn("BackwardDeliveryData", props)

    def test_the_real_client_asks_the_statuses_in_one_request_and_maps_the_answer(self):
        provider = self.real()
        FakeTransport.answers = {("TrackingDocument", "getStatusDocuments"): [
            {"Number": "20400000000001", "StatusCode": "9", "Status": "Одержано", "ScheduledDeliveryDate": "15.12.2026 10:00:00", "DocumentCost": "80", "RedeliverySum": "240"}]}
        answers = provider.statuses([{"number": "20400000000001", "phone": "380500000000"}])
        self.assertEqual((answers[0]["code"], answers[0]["scheduled_delivery_date"], answers[0]["document_cost"]), ("9", "2026-12-15", 80.0))
        self.assertEqual(FakeTransport.calls[-1][2], {"Documents": [{"DocumentNumber": "20400000000001", "Phone": "380500000000"}]})

    def test_the_label_urls_and_the_registry_calls_of_the_real_client(self):
        provider = self.real()
        doc = frappe._dict(provider_ref="REF1")
        self.assertIn("printMarking100x100/orders[]/REF1/type/pdf/zebra", provider.label_url([doc], "100x100"))
        self.assertIn("printDocument/orders[]/REF1/type/pdf", provider.label_url([doc], "a4"))
        FakeTransport.answers = {("ScanSheet", "insertDocuments"): [{"Ref": "SS1", "Number": "1234"}]}
        self.assertEqual(provider.registry_add(["REF1"]), {"ref": "SS1", "number": "1234"})
        provider.registry_remove("SS1", ["REF1"])
        provider.registry_delete("SS1")
        self.assertEqual([c[1] for c in FakeTransport.calls], ["insertDocuments", "removeDocuments", "deleteScanSheet"])

    def test_a_timeout_error_is_retryable_and_the_service_errors_have_human_texts(self):
        self.assertEqual(providers.human_error("x", "API key is invalid"), providers.ERR_KEY)
        self.assertEqual(providers.human_error("x", "RecipientsPhone is wrong"), providers.ERR_PHONE)
        self.assertEqual(providers.human_error("x", "RecipientAddress closed"), providers.ERR_WAREHOUSE)
        self.assertIn("вагу/габарити", providers.human_error("x", "Weight too big"))
        self.assertIn("Нова Пошта повернула помилку: щось", providers.human_error("77", "щось"))
        self.assertTrue(ProviderError(providers.ERR_NETWORK, retryable=True).retryable)


class TestSecrets(DeliveryCase):
    def test_the_key_is_a_password_and_not_returned(self):
        doc = frappe.get_doc(k.SETTING, self.setting)
        doc.mode = "live"
        doc.api_key = "SECRET-KEY-123"
        self.assertEqual(frappe.get_meta(k.SETTING).get_field("api_key").fieldtype, "Password")
        frappe.db.set_value(k.SETTING, self.setting, {"mode": "live", "sender_ref": "s", "sender_contact_ref": "c"})
        from frappe.utils.password import set_encrypted_password

        set_encrypted_password(k.SETTING, self.setting, "SECRET-KEY-123", "api_key")
        loaded = frappe.get_doc(k.SETTING, self.setting)
        self.assertNotEqual(loaded.api_key, "SECRET-KEY-123")
        self.assertEqual(loaded.get_password("api_key"), "SECRET-KEY-123")
        self.assertNotIn("SECRET-KEY-123", json.dumps(loaded.as_dict(), default=str))
        self.assertNotIn("SECRET-KEY-123", json.dumps(frappe.get_list(k.SETTING, fields=["*"], as_list=False), default=str))

    def test_the_key_does_not_get_into_error_texts(self):
        text = nova_poshta.mask("bad request for SECRET-KEY-123 here", "SECRET-KEY-123")
        self.assertEqual(text, "bad request for *** here")
        self.assertEqual(nova_poshta.mask("no key", ""), "no key")
        with mock.patch.object(nova_poshta.Transport, "post", return_value=(200, {"success": False, "errors": ["wrong SECRET-KEY-123"], "errorCodes": ["20000"]})), \
                mock.patch.object(nova_poshta, "assert_network_allowed"):
            with self.assertRaises(ProviderError) as caught:
                nova_poshta.Transport("SECRET-KEY-123").call("Address", "getCities")
        self.assertNotIn("SECRET-KEY-123", caught.exception.text)

    def test_the_key_is_not_copied_with_the_setting(self):
        self.assertTrue(frappe.get_meta(k.SETTING).get_field("api_key").no_copy)

    def test_the_label_url_with_the_key_is_built_on_the_server_only(self):
        # the form and the workplace give the browser the name of the waybill, never a URL of the service
        from beeone_app.delivery import workplace

        urls = workplace.label_url(["W1"], "a4")["urls"]
        self.assertTrue(all("apiKey" not in u and "novaposhta" not in u for u in urls))

    def test_the_emulator_in_a_working_base_is_forbidden(self):
        from beeone_app.sales.doctype.delivery_service_setting import delivery_service_setting as module

        developer_mode = frappe.conf.get("developer_mode")
        frappe.flags.in_test = False
        frappe.conf.developer_mode = 0
        try:
            with mock.patch("frappe.beeone.demo_mode.enabled", return_value=False):
                self.assertFalse(module.emulator_allowed())
                doc = frappe.get_doc(k.SETTING, self.setting)
                with self.assertRaisesRegex(frappe.ValidationError, "Емулятор у робочій базі заборонений"):
                    doc.validate()
            with mock.patch("frappe.beeone.demo_mode.enabled", return_value=True):
                self.assertTrue(module.emulator_allowed())
        finally:
            frappe.flags.in_test = True
            frappe.conf.developer_mode = developer_mode

    def test_a_waybill_made_in_the_emulator_is_not_sent_to_the_real_service(self):
        doc = self.created()
        frappe.db.set_value(k.SETTING, self.setting, "mode", "live")
        doc.reload()
        with self.assertRaises(frappe.ValidationError):
            doc.save()


class TestSetting(DeliveryCase):
    def test_one_setting_per_organization_and_service(self):
        with self.assertRaisesRegex(frappe.ValidationError, "уже налаштована"):
            self.make_setting()

    def test_the_address_belongs_to_the_place_and_is_not_a_post_box(self):
        doc = frappe.get_doc(k.SETTING, self.setting)
        doc.sender_city = self.lviv
        with self.assertRaisesRegex(frappe.ValidationError, "Адреса відправлення має належати місту відправлення"):
            doc.save()
        post = frappe.db.get_value(k.WAREHOUSE, {"city": self.kyiv, "warehouse_kind": "postomat", "is_active": 1})
        doc = frappe.get_doc(k.SETTING, self.setting)
        doc.sender_warehouse = post
        with self.assertRaisesRegex(frappe.ValidationError, "поштомата"):
            doc.save()

    def test_a_non_cash_payment_needs_the_contract(self):
        doc = frappe.get_doc(k.SETTING, self.setting)
        doc.contract, doc.default_payment_method = None, "non_cash"
        with self.assertRaisesRegex(frappe.ValidationError, "договір служби доставки"):
            doc.save()

    def test_a_setting_with_waybills_is_not_deleted(self):
        self.created()
        with self.assertRaisesRegex(frappe.ValidationError, "Є експрес-накладні за цим налаштуванням"):
            frappe.delete_doc(k.SETTING, self.setting, force=True)

    def test_connect_fills_the_sender_and_the_address_from_the_emulator(self):
        from beeone_app.delivery import setup_connection

        frappe.db.set_value(k.SETTING, self.setting, {"sender_ref": None, "sender_city": None, "sender_warehouse": None})
        result = setup_connection.connect(self.setting)
        self.assertTrue(result["ok"])
        doc = frappe.get_doc(k.SETTING, self.setting)
        self.assertEqual((doc.sender_title, doc.sender_phone), ("ФОП Демо Відправник", "380500000000"))
        self.assertIn("Підключено", doc.check_status)
        self.assertTrue(doc.sender_city and doc.sender_warehouse)

    def test_the_predefined_provider_is_protected(self):
        self.assertEqual(frappe.db.get_value(k.PROVIDER, k.PROVIDER_NP, "title"), "Нова Пошта")
        with self.assertRaisesRegex(frappe.ValidationError, "видаляти не можна"):
            frappe.delete_doc(k.PROVIDER, k.PROVIDER_NP, force=True)
        doc = frappe.get_doc(k.PROVIDER, k.PROVIDER_NP)
        doc.code = "other"
        with self.assertRaises(Exception):
            doc.save()

    def test_the_recipient_is_anonymized(self):
        from beeone_app.sales.doctype.delivery_recipient import delivery_recipient as module

        doc = self.created()
        module.anonymize(doc.recipient)
        recipient = frappe.get_doc(k.RECIPIENT, doc.recipient)
        self.assertEqual((recipient.last_name, recipient.phone, recipient.provider_recipient_ref), ("***", "***", None))


class TestMigration(DeliveryCase):
    """docs/доставка/емулятор-нової-пошти.md, група «Міграція»: the new fields of the existing DocTypes keep the data of a populated site."""

    def test_the_fields_exist_and_the_rows_keep_their_data(self):
        self.assertTrue(frappe.db.has_column(k.ORDER, "delivery_state"))
        self.assertTrue(frappe.db.has_column(k.SHIPMENT, "no_delivery"))
        order, shipment = self.order(), self.shipment()
        # a row written before the migration has an empty state of the order; the column of the shipment is NOT NULL with the default 0
        frappe.db.sql("update `tabCustomer Order` set delivery_state = null where name = %s", (order.name,))
        before = (frappe.db.get_value("Customer Order", order.name, ["number", "document_amount", "counterparty", "docstatus"]),
                  frappe.db.get_value("Sales Shipment", shipment.name, ["number", "document_amount", "counterparty", "docstatus"]))
        install.execute()
        install.execute()  # idempotent
        from beeone_app.patches import t2788_delivery_fields

        t2788_delivery_fields.execute()
        t2788_delivery_fields.execute()
        self.assertEqual(frappe.db.get_value("Customer Order", order.name, "delivery_state"), "no_waybill")
        self.assertEqual(frappe.db.get_value("Sales Shipment", shipment.name, "no_delivery"), 0)
        after = (frappe.db.get_value("Customer Order", order.name, ["number", "document_amount", "counterparty", "docstatus"]),
                 frappe.db.get_value("Sales Shipment", shipment.name, ["number", "document_amount", "counterparty", "docstatus"]))
        self.assertEqual(before, after)

    def test_a_value_set_by_a_user_is_not_overwritten(self):
        order, shipment = self.order(), self.shipment()
        frappe.db.set_value("Customer Order", order.name, "delivery_state", "arrived")
        frappe.db.set_value("Sales Shipment", shipment.name, "no_delivery", 1)
        install.execute()
        self.assertEqual(frappe.db.get_value("Customer Order", order.name, "delivery_state"), "arrived")
        self.assertEqual(frappe.db.get_value("Sales Shipment", shipment.name, "no_delivery"), 1)

    def test_the_provider_role_and_the_register_are_created_once(self):
        install.execute()
        install.execute()
        self.assertEqual(frappe.db.count(k.PROVIDER, {"code": k.PROVIDER_NP}), 1)
        self.assertEqual(frappe.db.count("Role", {"role_name": "Менеджер доставки"}), 1)
        self.assertTrue(frappe.db.exists("Register", k.REGISTER))
        self.assertEqual(frappe.db.count("Register", {"register_doctype": k.REGISTER}), 1)

    def test_the_bank_receipt_has_the_new_kind_and_keeps_the_old_ones(self):
        options = frappe.get_meta("Bank Receipt").get_field("operation_kind").options.split("\n")
        self.assertIn("from_delivery_service", options)
        for old in ("customer_payment", "supplier_refund", "from_acquirer", "collection", "other_settlements"):
            self.assertIn(old, options)
        self.assertTrue(frappe.get_meta("Bank Statement Line").has_field("recognition_note"))
