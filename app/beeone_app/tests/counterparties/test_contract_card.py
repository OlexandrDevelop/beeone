# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The tab «Договори» of the counterparty card: list, creation, deletion, the main contract."""

from unittest.mock import patch

import frappe

from beeone_app.counterparties import contract_card
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.counterparties import make_counterparty

CONTRACT = "Counterparty Contract"


class TestContractCard(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.organization = make_organization()
        self.cp = make_counterparty(is_customer=1)

    def _create(self, cp=None, **values):
        values = {"organization": self.organization.name, "contract_date": "2026-01-10", **values}
        return contract_card.create((cp or self.cp).name, frappe.as_json(values))["name"]

    def _main(self):
        return frappe.db.get_value("Counterparty", self.cp.name, "main_contract")

    def _used(self):
        return patch("beeone_app.counterparties.usage.contract_usage", return_value=[("Customer Order", "X-1")])

    def _as(self, *roles):
        user = frappe.get_doc({"doctype": "User", "email": f"{frappe.generate_hash(length=8)}@example.com",
                               "first_name": "Т", "last_name": "Т", "send_welcome_email": 0, "roles": [{"role": r} for r in roles]})
        user.insert(ignore_permissions=True)
        frappe.set_user(user.name)
        self.addCleanup(frappe.set_user, "Administrator")

    def test_create_uses_defaults_and_first_is_main(self):
        modified = frappe.db.get_value("Counterparty", self.cp.name, "modified")
        first = self._create(contract_number="7")
        doc = frappe.get_doc(CONTRACT, first)
        self.assertEqual((doc.counterparty, doc.contract_kind, doc.settlement_mode), (self.cp.name, "with_customer", "by_contract"))
        self.assertEqual(doc.contract_name, "Договір № 7 від 10.01.2026")
        self.assertTrue(doc.settlement_currency)
        self.assertEqual(self._main(), first)
        # an open card with unsaved changes can still be saved
        self.assertEqual(frappe.db.get_value("Counterparty", self.cp.name, "modified"), modified)

    def test_values_outside_the_dialog_are_ignored(self):
        other = make_counterparty()
        name = self._create(counterparty=other.name, deletion_mark=1, credit_limit=5000)
        self.assertEqual(frappe.db.get_value(CONTRACT, name, ["counterparty", "deletion_mark"]), (self.cp.name, 0))

    def test_supplier_kind_by_default(self):
        supplier = make_counterparty(is_customer=0, is_supplier=1)
        self.assertEqual(contract_card.new_values(supplier.name)["values"]["contract_kind"], "with_supplier")

    def test_list(self):
        a = self._create(contract_date="2026-01-10")
        b = self._create(contract_date="2026-02-10")
        c = self._create(contract_date="2026-03-10")
        frappe.db.set_value(CONTRACT, c, "deletion_mark", 1)
        self._create(cp=make_counterparty())
        result = contract_card.get_list(self.cp.name)
        self.assertEqual([r["name"] for r in result["rows"]], [a, b, c])  # the main, the newest, the marked
        self.assertEqual([bool(r["is_main"]) for r in result["rows"]], [True, False, False])
        self.assertTrue(result["can_create"] and result["can_write"] and result["can_set_main"])

    def test_unused_main_contract_is_deleted_and_replaced(self):
        a, b = self._create(), self._create(contract_date="2026-02-10")
        self.assertEqual(contract_card.removal(a), {"action": "delete", "used_in": None})
        contract_card.remove(a, "delete")
        self.assertFalse(frappe.db.exists(CONTRACT, a))
        self.assertEqual(self._main(), b)
        contract_card.remove(b, "delete")
        self.assertFalse(self._main())

    def test_used_contract_is_only_marked_and_restored(self):
        a = self._create()
        with self._used():
            self.assertEqual(contract_card.removal(a)["action"], "mark")
            # confirmed as a deletion before the first document appeared
            with self.assertRaises(frappe.ValidationError):
                contract_card.remove(a, "delete")
            contract_card.remove(a, "mark")
            self.assertEqual(frappe.db.get_value(CONTRACT, a, "deletion_mark"), 1)
            self.assertFalse(self._main())
            contract_card.restore(a)
        self.assertEqual(frappe.db.get_value(CONTRACT, a, "deletion_mark"), 0)
        self.assertEqual(self._main(), a)

    def test_real_document_blocks_deletion(self):
        a = self._create()
        frappe.get_doc({"doctype": "Customer Order", "organization": self.organization.name, "counterparty": self.cp.name,
                        "contract": a}).db_insert()
        self.assertEqual(contract_card.removal(a)["action"], "mark")

    def test_manager_marks_unused_only(self):
        a = self._create()
        self._as("Менеджер з продажу")
        self.assertEqual(contract_card.removal(a)["action"], "mark")
        with self._used(), self.assertRaises(frappe.PermissionError):
            contract_card.remove(a, "mark")
        contract_card.remove(a, "mark")
        self.assertEqual(frappe.db.get_value(CONTRACT, a, "deletion_mark"), 1)

    def test_storekeeper_cannot_change(self):
        a = self._create()
        self._as("Комірник")
        result = contract_card.get_list(self.cp.name)
        self.assertFalse(result["can_create"] or result["can_write"] or result["can_set_main"])
        for call in (lambda: contract_card.remove(a, "mark"), lambda: self._create(), lambda: contract_card.set_main(a)):
            with self.assertRaises(frappe.PermissionError):
                call()

    def test_purchaser_does_not_remove_customer_contract(self):
        a = self._create()
        self._as("Закупівельник")
        with self.assertRaises(frappe.ValidationError):
            contract_card.remove(a, "mark")

    def test_set_main(self):
        a, b = self._create(), self._create()
        contract_card.set_main(b)
        self.assertEqual(self._main(), b)
        frappe.db.set_value(CONTRACT, a, "deletion_mark", 1)
        with self.assertRaises(frappe.ValidationError):
            contract_card.set_main(a)
