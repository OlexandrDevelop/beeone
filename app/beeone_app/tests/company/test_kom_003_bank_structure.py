# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

TEXT_TYPES = ("Text", "Small Text", "Long Text")


class TestKom003BankStructure(HiveFirmTestCase):
    """Structure, permission and factory contracts for KOM-003: Bank (банки), per docs/компанія/банки.md."""

    def _doctype_json(self) -> dict:
        path = (
            Path(__file__).resolve().parents[2]
            / "company"
            / "doctype"
            / "bank"
            / "bank.json"
        )
        self.assertTrue(path.is_file(), f"DocType 'Bank' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _make_bank(self, *args, **kwargs):
        try:
            from beeone_app.tests.factories.company import make_bank
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_bank is missing: {exc}")
        return make_bank(*args, **kwargs)

    def test_doctype_fields(self):
        """Bank має поля з очікуваними типами і довжинами; клас від HiveFirmCatalog; без табличних частин."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Bank")
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        fields = self._fields()
        expected = [
            ("mfo", ("Data",), 9),
            ("title", ("Data",), 150),
            ("edrpou", ("Data",), 8),
            ("swift", ("Data",), 11),
            ("counterparty", ("Link",), None),
            ("city", ("Data",), 100),
            ("address", TEXT_TYPES, None),
            ("phone", ("Data",), 50),
            ("is_active", ("Check",), None),
            ("is_manual", ("Check",), None),
            ("comment", TEXT_TYPES, None),
            ("deletion_mark", ("Check",), None),
        ]
        for fieldname, types, length in expected:
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing")
                self.assertIn(fields[fieldname].get("fieldtype"), types)
                if length is not None:
                    self.assertEqual(int(fields[fieldname].get("length") or 0), length)
        self.assertFalse([f for f in data["fields"] if f.get("fieldtype") in ("Table", "Table MultiSelect")])
        self.assertFalse(fields["counterparty"].get("depends_on"))

        try:
            mod = importlib.import_module("beeone_app.company.doctype.bank.bank")
        except ImportError as exc:
            self.fail(f"Bank controller module is missing: {exc}")
        from beeone_app.core.catalog import HiveFirmCatalog

        cls = getattr(mod, "Bank", None)
        self.assertIsNotNone(cls, "Class Bank not found")
        self.assertTrue(issubclass(cls, HiveFirmCatalog))

    def test_required_flags(self):
        """mfo і title — reqd=1, решта — ні."""
        fields = self._fields()
        for name in ("mfo", "title"):
            with self.subTest(required=name):
                self.assertIn(name, fields)
                self.assertTrue(fields[name].get("reqd"))
        for name in ("edrpou", "swift", "counterparty", "city", "address", "phone",
                     "is_active", "is_manual", "comment", "deletion_mark"):
            with self.subTest(optional=name):
                self.assertIn(name, fields)
                self.assertFalse(fields[name].get("reqd"))

    def test_autoname_is_mfo(self):
        """make_bank('300001').name == '300001'; mfo унікальний."""
        data = self._doctype_json()
        self.assertEqual(data.get("autoname"), "field:mfo")
        self.assertEqual(data.get("title_field"), "title")
        self.assertTrue(self._fields()["mfo"].get("unique"))
        doc = self._make_bank("300001")
        self.assertEqual(doc.name, "300001")
        self.assertEqual(doc.mfo, "300001")
        self.assertTrue(frappe.db.exists("Bank", "300001"))

    def test_defaults(self):
        """Новий банк: is_active == 1, is_manual == 1, deletion_mark == 0."""
        fields = self._fields()
        self.assertEqual(str(fields["is_active"].get("default")), "1")
        self.assertEqual(str(fields["is_manual"].get("default")), "1")
        self.assertIn(str(fields["deletion_mark"].get("default") or "0"), ("0",))
        doc = frappe.new_doc("Bank")
        self.assertEqual(int(doc.is_active), 1)
        self.assertEqual(int(doc.is_manual), 1)
        self.assertEqual(int(doc.deletion_mark or 0), 0)
        saved = self._make_bank()
        self.assertEqual(int(saved.is_active), 1)
        self.assertEqual(int(saved.is_manual), 1)
        self.assertEqual(int(saved.deletion_mark), 0)

    def test_is_manual_read_only(self):
        """is_manual: read_only=1, вкладка «Додатково» (comment — теж на ній)."""
        data = self._doctype_json()
        fields = self._fields()
        self.assertTrue(fields["is_manual"].get("read_only"))
        order = [f["fieldname"] for f in data["fields"]]
        tab_idx = [i for i, f in enumerate(data["fields"]) if f.get("fieldtype") == "Tab Break"]
        self.assertTrue(tab_idx, "Bank must have a tab 'Додатково' (Tab Break)")
        extra = [i for i in tab_idx if data["fields"][i].get("label") in ("Додатково", "Additional", "More Info", "Additional Info")]
        self.assertTrue(extra, "Tab Break for 'Додатково' is missing")
        start = extra[0]
        self.assertGreater(order.index("is_manual"), start)
        self.assertGreater(order.index("comment"), start)

    def test_counterparty_link_target(self):
        """counterparty посилається на DocType контрагентів."""
        self.assertEqual(self._fields()["counterparty"].get("options"), "Counterparty")
        self.assertTrue(frappe.db.exists("DocType", "Counterparty"))

    def test_not_hierarchical(self):
        """Bank — не дерево, без власника."""
        data = self._doctype_json()
        self.assertFalse(data.get("is_tree"))
        self.assertFalse(data.get("nsm_parent_field"))
        fields = self._fields()
        for name in ("owner", "parent_bank", "owner_link"):
            self.assertNotIn(name, fields)
        links = [f["fieldname"] for f in data["fields"] if f.get("fieldtype") == "Link"]
        self.assertEqual(links, ["counterparty"], f"Unexpected Link fields (owner?): {links}")

    def test_search_fields(self):
        """search_fields містить title, mfo, swift, edrpou."""
        data = self._doctype_json()
        search = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        for name in ("title", "mfo", "swift", "edrpou"):
            self.assertIn(name, search)

    def test_permissions_read_all(self):
        """«Касир» читає Bank."""
        doc = self._make_bank()
        with self.as_user(["Касир"]):
            self.assertEqual(frappe.get_list("Bank", filters={"name": doc.name}, pluck="name"), [doc.name])
            frappe.get_doc("Bank", doc.name).check_permission("read")

    def test_permissions_write_roles(self):
        """«Бухгалтер», «Керівник», «Адміністратор» створюють банк; «Касир» -> PermissionError."""
        for role in ("Бухгалтер", "Керівник", "Адміністратор"):
            with self.subTest(role=role), self.as_user([role]):
                doc = self._make_bank()
                self.assertTrue(frappe.db.exists("Bank", doc.name))
        with self.as_user(["Касир"]):
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                self._make_bank()

    def test_deletion_mark_admin_only(self):
        """deletion_mark: permlevel 1; «Бухгалтер» не змінює, «Адміністратор» змінює."""
        self.assertEqual(int(self._fields()["deletion_mark"].get("permlevel") or 0), 1)
        doc = self._make_bank()
        with self.as_user(["Бухгалтер"]):
            d = frappe.get_doc("Bank", doc.name)
            d.deletion_mark = 1
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                d.save()
        with self.as_user(["Адміністратор"]):
            d = frappe.get_doc("Bank", doc.name)
            d.deletion_mark = 1
            d.save()
        self.assertEqual(int(frappe.db.get_value("Bank", doc.name, "deletion_mark")), 1)

    def test_desk_registration(self):
        """DESK['Компанія'] містить Bank."""
        from beeone_app.company.platform import DESK

        self.assertIn("company", DESK)
        self.assertIn("Bank", desk_names(DESK["company"]))

    def test_factory_make_bank_unique(self):
        """Два make_bank() дають різні МФО (6 цифр) і назви; is_manual=1, is_active=1."""
        a = self._make_bank()
        b = self._make_bank()
        self.assertNotEqual(a.mfo, b.mfo)
        self.assertNotEqual(a.title, b.title)
        for d in (a, b):
            self.assertRegex(d.mfo, r"^\d{6}$")
            self.assertEqual(int(d.is_manual), 1)
            self.assertEqual(int(d.is_active), 1)
            self.assertTrue(frappe.db.exists("Bank", d.name))
