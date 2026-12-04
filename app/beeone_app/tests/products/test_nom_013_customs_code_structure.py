# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
import random
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase


def _free_code(length=10):
    """Random all-digit code that is not yet used on the shared stack."""
    while True:
        code = "".join(random.choice("0123456789") for _ in range(length))
        if not frappe.db.exists("Customs Code", {"customs_code": code}):
            return code


class TestNom013CustomsCodeStructure(HiveFirmTestCase):
    """NOM-013: Коди УКТЗЕД — структура згідно з docs/номенклатура/коди-уктзед.md (джерело істини)."""

    module = "Products"

    def _json(self) -> dict:
        path = (
            Path(__file__).resolve().parents[2]
            / "products" / "doctype" / "customs_code" / "customs_code.json"
        )
        self.assertTrue(path.is_file(), f"DocType 'Customs Code' JSON is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._json().get("fields", []) if f.get("fieldname")}

    def _factory(self, **values):
        try:
            from beeone_app.tests.factories.products import make_customs_code
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_customs_code is missing: {exc}")
        return make_customs_code(**values)

    def _new(self, **values):
        values.setdefault("doctype", "Customs Code")
        return frappe.get_doc(values)

    def test_customs_code_fields(self):
        """Поля, типи, обов'язковість, дерево і заголовок за docs (не за застарілою специфікацією)."""
        data = self._json()
        self.assertEqual(data.get("name"), "Customs Code")
        self.assertEqual(str(data.get("module")).lower(), "products")
        self.assertTrue(data.get("is_tree"), "Customs Code must be a tree (is_group/parent_code)")
        self.assertEqual(data.get("nsm_parent_field"), "parent_code")
        self.assertEqual(data.get("title_field"), "customs_name")
        self.assertIn("customs_code", str(data.get("search_fields")))
        self.assertIn("customs_name", str(data.get("search_fields")))

        fields = self._fields()
        for name in ("is_group", "parent_code", "customs_code", "customs_name", "uom", "disabled"):
            self.assertIn(name, fields, f"field {name} missing")
        # Поля зі специфікації, яких немає в docs, не вигадуємо.
        for name in ("code", "title", "parent_customs_code", "is_imported", "deletion_mark"):
            self.assertNotIn(name, fields, f"field {name} contradicts docs")

        self.assertEqual(fields["is_group"]["fieldtype"], "Check")
        self.assertEqual(fields["disabled"]["fieldtype"], "Check")
        self.assertEqual(fields["customs_code"]["fieldtype"], "Data")
        self.assertEqual(int(fields["customs_code"]["length"]), 10)
        self.assertTrue(fields["customs_code"].get("reqd"))
        self.assertTrue(fields["customs_code"].get("unique"))
        self.assertEqual(fields["customs_name"]["fieldtype"], "Data")
        self.assertEqual(int(fields["customs_name"]["length"]), 1000)
        self.assertTrue(fields["customs_name"].get("reqd"))
        self.assertEqual(fields["parent_code"]["fieldtype"], "Link")
        self.assertEqual(fields["parent_code"]["options"], "Customs Code")
        self.assertFalse(fields["parent_code"].get("reqd"))
        self.assertEqual(fields["uom"]["fieldtype"], "Link")
        self.assertEqual(fields["uom"]["options"], "UOM")
        self.assertFalse(fields["uom"].get("reqd"))

    def test_controller_class(self):
        try:
            mod = importlib.import_module("beeone_app.products.doctype.customs_code.customs_code")
        except ImportError as exc:
            self.fail(f"Customs Code controller module is missing: {exc}")
        self.assertTrue(hasattr(mod, "CustomsCode"), "class CustomsCode is missing")

    def test_permissions_json(self):
        perms = {p["role"]: p for p in self._json().get("permissions", [])}
        for role in ("Керівник", "Бухгалтер-обліковець"):
            self.assertIn(role, perms)
            for right in ("read", "write", "create"):
                self.assertTrue(perms[role].get(right), f"{role}: {right}")
        for role in ("Менеджер з продажу", "Закупівельник", "Комірник", "Касир"):
            self.assertIn(role, perms)
            self.assertTrue(perms[role].get("read"))
            self.assertFalse(perms[role].get("write"))
            self.assertFalse(perms[role].get("create"))
            self.assertFalse(perms[role].get("delete"))

    def test_factory_make_customs_code(self):
        group = self._factory(is_group=1, customs_code=_free_code(4))
        self.assertEqual(group.is_group, 1)
        item = self._factory()
        self.assertEqual(len(item.customs_code), 10)
        self.assertTrue(item.customs_code.isdigit())
        self.assertTrue(item.customs_name)
        self.assertEqual(item.is_group, 0)
        self.assertEqual(item.disabled, 0)
        other = self._factory()
        self.assertNotEqual(item.customs_code, other.customs_code)

    def test_code_must_be_digits_of_allowed_length(self):
        msg = "Код УКТЗЕД має містити 2, 4, 6, 8 або 10 цифр"
        for bad in ("123", "12345", "1234567", "12345678901", "12AB567890", "1234 56789"):
            with self.subTest(code=bad):
                self.assertFrappeError(
                    lambda c=bad: self._new(customs_code=c, customs_name="Тест").insert(ignore_permissions=True),
                    msg,
                )

    def test_required_fields(self):
        self.assertFrappeError(
            lambda: self._new(customs_code="", customs_name="Тест").insert(ignore_permissions=True),
            "Не заповнено поле „Код“",
        )
        self.assertFrappeError(
            lambda: self._new(customs_code=_free_code(), customs_name="").insert(ignore_permissions=True),
            "Не заповнено поле „Найменування“",
        )

    def test_code_unique(self):
        existing = self._factory()
        self.assertFrappeError(
            lambda: self._new(customs_code=existing.customs_code, customs_name="Дубль").insert(ignore_permissions=True),
            f"Код „{existing.customs_code}“ уже існує",
        )

    def test_spaces_and_dashes_stripped(self):
        raw = _free_code(10)
        doc = self._new(customs_code=f"{raw[:4]} {raw[4:6]}-{raw[6:]}", customs_name="Тест").insert(ignore_permissions=True)
        self.assertEqual(doc.customs_code, raw)

    def test_length_defines_group_or_item(self):
        self.assertFrappeError(
            lambda: self._new(customs_code=_free_code(4), customs_name="Тест", is_group=0).insert(ignore_permissions=True),
            "Код довжиною 4 знаків може бути лише групою",
        )
        with self.assertRaises(frappe.ValidationError):
            self._new(customs_code=_free_code(10), customs_name="Тест", is_group=1).insert(ignore_permissions=True)

    def test_is_group_immutable_after_save(self):
        group = self._factory(is_group=1, customs_code=_free_code(6))
        group.is_group = 0
        with self.assertRaises(frappe.ValidationError) as ctx:
            group.save(ignore_permissions=True)
        self.assertIn("Ознаку групи не можна змінити після запису", str(ctx.exception))

    def test_parent_must_be_group_with_prefix(self):
        code = _free_code(10)
        parent = self._factory(is_group=1, customs_code=code[:4])
        child = self._factory(customs_code=code, parent_code=parent.name)
        self.assertEqual(child.parent_code, parent.name)

        leaf = self._factory()
        with self.assertRaises(frappe.ValidationError):
            self._new(customs_code=_free_code(), customs_name="Тест", parent_code=leaf.name).insert(ignore_permissions=True)

        other_code = _free_code(10)
        while other_code.startswith(parent.customs_code):
            other_code = _free_code(10)
        self.assertFrappeError(
            lambda: self._new(customs_code=other_code, customs_name="Тест", parent_code=parent.name).insert(ignore_permissions=True),
            f"Код „{other_code}“ не входить у групу",
        )

    def test_group_has_no_uom(self):
        from beeone_app.tests.factories.products import make_uom
        uom = make_uom()
        self.assertFrappeError(
            lambda: self._new(customs_code=_free_code(2), customs_name="Тест", is_group=1, uom=uom.name).insert(ignore_permissions=True),
            "Група не має одиниці",
        )
        item = self._factory(uom=uom.name)
        self.assertEqual(item.uom, uom.name)

    def test_title_in_link_and_search(self):
        item = self._factory(customs_name="Кінь живий")
        self.assertEqual(frappe.get_meta("Customs Code").title_field, "customs_name")
        found = frappe.get_list("Customs Code", filters={"customs_code": ["like", item.customs_code[:6] + "%"]}, pluck="name")
        self.assertIn(item.name, found)

    def test_permissions_real_actions(self):
        item = self._factory()
        for role in ("Керівник", "Бухгалтер-обліковець"):
            with self.subTest(role=role), self.as_user([role]):
                doc = frappe.get_doc({
                    "doctype": "Customs Code", "customs_code": _free_code(), "customs_name": "Роль " + role,
                }).insert()
                doc.customs_name = "Змінено"
                doc.save()
        for role in ("Менеджер з продажу", "Закупівельник", "Комірник", "Касир"):
            with self.subTest(role=role), self.as_user([role]):
                self.assertIn(item.name, frappe.get_list("Customs Code", pluck="name"))
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc({
                        "doctype": "Customs Code", "customs_code": _free_code(), "customs_name": "Заборонено",
                    }).insert()
                doc = frappe.get_doc("Customs Code", item.name)
                doc.customs_name = "Заборонено"
                with self.assertRaises(frappe.PermissionError):
                    doc.save()

    def test_desk_and_translations(self):
        from beeone_app.products.platform import DESK
        self.assertTrue(any("Customs Code" in v for v in DESK.values()), "Customs Code is not on the desk")
        path = Path(__file__).resolve().parents[2] / "products" / "translations" / "uk.csv"
        with path.open(encoding="utf-8") as stream:
            tr = {r[0].strip(): r[1].strip() for r in csv.reader(stream) if len(r) >= 2 and r[0].strip()}
        for key in ("Customs Code", "Is Group", "Parent Code", "Customs Name", "Disabled"):
            self.assertIn(key, tr, f"translation for {key} missing")
        self.assertIn("Код УКТЗЕД має містити 2, 4, 6, 8 або 10 цифр", tr)
