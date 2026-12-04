# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for DocType UOM (docs/номенклатура/класифікатор-одиниць.md)."""

import random

import frappe
from frappe.tests.utils import FrappeTestCase
from beeone_app.patches.t1016_uom_contract import execute as execute_uom_patch
from beeone_app.tests.factories.products import make_uom


def _free_code():
    """Digits-only UOM code (the field allows 3 characters) not used by any existing row."""
    used = set(frappe.get_all("UOM", pluck="code"))
    while True:
        code = str(random.randint(100, 999))
        if code not in used:
            return code


class TestUOMContract(FrappeTestCase):
    module = "Products"

    def setUp(self):
        super().setUp()
        self._uom_names_before = set(frappe.get_all("UOM", pluck="name"))
        self._contacts_before = set(frappe.get_all("Contact", pluck="name"))
        self.addCleanup(self._remove_created)

    def _remove_created(self):
        # Remove everything this test left, including committed rows.
        frappe.db.rollback()
        for name in set(frappe.get_all("Contact", pluck="name")) - self._contacts_before:
            frappe.delete_doc("Contact", name, force=True, ignore_permissions=True)
        for name in set(frappe.get_all("UOM", pluck="name")) - self._uom_names_before:
            frappe.delete_doc("UOM", name, force=True, ignore_permissions=True)
        frappe.db.commit()

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._uom_before = set(frappe.get_all("UOM", pluck="name"))
        cls._contact_before = set(frappe.get_all("Contact", pluck="name"))

    @classmethod
    def tearDownClass(cls):
        # The migration test commits; remove what this class left so that
        # other tests counting UOM rows (NOM-003) see only the seeded data.
        frappe.db.rollback()
        for name in set(frappe.get_all("Contact", pluck="name")) - cls._contact_before:
            frappe.delete_doc("Contact", name, force=True, ignore_permissions=True)
        for name in set(frappe.get_all("UOM", pluck="name")) - cls._uom_before:
            frappe.delete_doc("UOM", name, force=True, ignore_permissions=True)
        frappe.db.commit()
        super().tearDownClass()

    def test_mandatory_name_and_symbol(self):
        with self.assertRaises(frappe.ValidationError):
            doc = frappe.get_doc({"doctype": "UOM", "uom_name": "", "symbol": "тст"})
            doc.insert(ignore_permissions=True)

        with self.assertRaises(frappe.ValidationError):
            doc = frappe.get_doc({
                "doctype": "UOM",
                "uom_name": f"Unit {frappe.generate_hash(length=6)}",
                "symbol": "",
            })
            doc.insert(ignore_permissions=True)

    def test_code_must_be_digits(self):
        with self.assertRaises(frappe.ValidationError):
            doc = frappe.get_doc({
                "doctype": "UOM",
                "uom_name": f"Unit {frappe.generate_hash(length=6)}",
                "symbol": f"u{frappe.generate_hash(length=4)}",
                "code": "ABC",
            })
            doc.insert(ignore_permissions=True)

    def test_code_uniqueness(self):
        code = _free_code()
        first = make_uom(code=code)
        with self.assertRaises(frappe.ValidationError):
            make_uom(code=code)

    def test_symbol_uniqueness(self):
        sym = f"s{frappe.generate_hash(length=6)}"
        first = make_uom(symbol=sym)
        with self.assertRaises(frappe.ValidationError):
            make_uom(symbol=sym)

    def test_name_uniqueness(self):
        name = f"Унікальна Одиниця {frappe.generate_hash(length=6)}"
        first = make_uom(uom_name=name)
        with self.assertRaises(frappe.ValidationError):
            make_uom(uom_name=name.lower())

    def test_predefined_element_protection(self):
        existing = frappe.db.get_value("UOM", {"predefined_id": "piece"}, "name")
        if existing:
            doc = frappe.get_doc("UOM", existing)
        else:
            doc = frappe.get_doc({
                "doctype": "UOM",
                "uom_name": "шт",
                "symbol": "шт",
                "predefined_id": "piece",
            })
            doc.insert(ignore_permissions=True)

        doc.disabled = 1
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)

    def test_migration_preserves_deletion_mark_into_disabled(self):
        frappe.db.sql(
            'ALTER TABLE "tabUOM" ADD COLUMN IF NOT EXISTS "deletion_mark" smallint DEFAULT 0'
        )
        frappe.db.commit()

        tag = frappe.generate_hash(length=6)
        code = _free_code()
        uom_name = f"Migrate UOM {tag}"
        symbol = f"m{tag}"
        doc = frappe.get_doc({
            "doctype": "UOM",
            "uom_name": uom_name,
            "symbol": symbol,
            "code": code,
        })
        doc.insert(ignore_permissions=True)

        contact = frappe.get_doc({
            "doctype": "Contact",
            "first_name": "UOM Link Ref",
            "links": [{"link_doctype": "UOM", "link_name": doc.name}],
        }).insert(ignore_permissions=True)

        frappe.db.sql(
            f'UPDATE "tabUOM" SET "deletion_mark" = 1, "disabled" = 0 WHERE "name" = \'{doc.name}\''
        )
        frappe.db.commit()

        execute_uom_patch()

        val = frappe.db.get_value(
            "UOM", doc.name, ["disabled", "code", "symbol"], as_dict=True
        )
        self.assertEqual(val.disabled, 1)
        self.assertEqual(val.code, code)
        self.assertEqual(val.symbol, symbol)

        ref = frappe.db.get_value("Dynamic Link", {"parent": contact.name}, "link_name")
        self.assertEqual(ref, doc.name)
