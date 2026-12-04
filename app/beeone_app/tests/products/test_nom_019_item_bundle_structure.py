# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for NOM-019: Набори номенклатури — структура: DocType Item Bundle.

Source of truth: docs/номенклатура/набори.md
Sections:
- «Структура»: без ієрархії; ключ запису — bundle_item (1:1 з номенклатурою-набором); власного коду немає;
  подання в посиланнях — найменування номенклатури-набору.
- «Поля»: bundle_item (Посилання: Номенклатура, обов'язкове), comment (Текст), disabled (Булево).
- «Табличні частини»: «Склад набору» (components): component, item_variant, qty, uom, conversion_factor, cost_share.
- «Права»: Керівник, Менеджер з продажу, Закупівельник — читання, створення, зміна;
  Комірник, Касир, Бухгалтер — читання; інші — немає.

Defect notice:
Task spec tasks/номенклатура/NOM-019-набори-структура.md («Що зробити», пп. 2–3) contradicts the docs:
1. Spec fields title/deletion_mark; docs «Поля»: власного найменування немає (береться з номенклатури-набору),
   позначка на видалення — `disabled`.
2. Spec child table `items` with item/qty/uom; docs «Табличні частини»: `components` with component, item_variant,
   qty, uom, conversion_factor, cost_share (uom обов'язкова, Link UOM).
3. Spec qty Float(15,3) required; docs: Число(15,3), > 0.
Tests follow the docs. Deferred (no tests or stubs; the behaviour belongs to later tasks or the objects do not exist yet):
- server checks of «Перевірки при записі» (тип «Набір», єдиний склад, дозволені типи компонентів, належність
  характеристики й одиниці, Σ cost_share = 100, дублі рядків, перерахунок conversion_factor);
- розклад набору в документах продажу, залишок набору, форми, команди, deletion cascade.
"""

import csv
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

DEFECTIVE_FIELDS = ("title", "deletion_mark", "items")
DEFECTIVE_ROW_FIELDS = ("item",)
ROLES_WRITE = ("Керівник", "Менеджер з продажу", "Закупівельник")
ROLES_READ = ("Комірник", "Касир", "Бухгалтер")


class TestNom019ItemBundleStructure(HiveFirmTestCase):
    """Contract tests for DocType Item Bundle according to docs/номенклатура/набори.md."""

    module = "Products"

    # ---------- helpers ----------

    def _json_path(self, name="item_bundle") -> Path:
        return Path(__file__).resolve().parents[2] / "products" / "doctype" / name / f"{name}.json"

    def _doctype_json(self, name="item_bundle") -> dict:
        path = self._json_path(name)
        self.assertTrue(path.is_file(), f"DocType JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self, name="item_bundle") -> dict:
        return {f["fieldname"]: f for f in self._doctype_json(name).get("fields", []) if f.get("fieldname")}

    def _require_doctype(self):
        if not frappe.db.exists("DocType", "Item Bundle"):
            self.fail("DocType 'Item Bundle' is not installed in the database")

    def _factory(self):
        try:
            from beeone_app.tests.factories.products import make_item_bundle
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_item_bundle is missing: {exc}")
        return make_item_bundle

    def _load_uk_translations(self) -> dict:
        csv_path = Path(__file__).resolve().parents[2] / "products" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translations file is missing at {csv_path}")
        translations = {}
        with csv_path.open(encoding="utf-8") as stream:
            for row in csv.reader(stream):
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def _values(self) -> dict:
        from beeone_app.tests.factories.products import make_item

        bundle = make_item(item_type="bundle")
        component = make_item()
        return {
            "doctype": "Item Bundle",
            "bundle_item": bundle.name,
            "components": [
                {"component": component.name, "qty": 2, "uom": component.stock_uom, "conversion_factor": 1}
            ],
        }

    # ---------- schema ----------

    def test_bundle_fields(self):
        """Item Bundle містить набір, коментар, позначку й ТЧ складу; хибних полів зі специфікації немає."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Item Bundle")
        self.assertEqual(str(data.get("module")).strip().lower(), "products")
        self.assertFalse(bool(data.get("is_submittable")))
        self.assertFalse(bool(data.get("is_tree")), "docs «Структура»: ієрархії немає")
        self.assertFalse(bool(data.get("istable")))
        fields = self._fields()
        for bad in DEFECTIVE_FIELDS:
            self.assertNotIn(bad, fields, f"Field '{bad}' is not in docs «Поля»")
        for name in ("bundle_item", "comment", "disabled", "components"):
            self.assertIn(name, fields, f"Field '{name}' must exist per docs «Поля»")

    def test_field_types_and_properties(self):
        """Типи, посилання й обов'язковість полів шапки відповідають таблиці «Поля»."""
        f = self._fields()
        self.assertEqual(f["bundle_item"]["fieldtype"], "Link")
        self.assertEqual(f["bundle_item"]["options"], "Item")
        self.assertTrue(bool(f["bundle_item"].get("reqd")))
        self.assertTrue(bool(f["bundle_item"].get("unique")), "на один набір рівно один склад")
        self.assertIn(f["comment"]["fieldtype"], ("Text", "Small Text", "Long Text"))
        self.assertFalse(bool(f["comment"].get("reqd")))
        self.assertEqual(f["disabled"]["fieldtype"], "Check")
        self.assertEqual(f["components"]["fieldtype"], "Table")
        self.assertEqual(f["components"]["options"], "Item Bundle Item")

    def test_components_child_table(self):
        """ТЧ «Склад набору»: колонки, типи й обов'язковість за docs «Табличні частини»."""
        child = self._doctype_json("item_bundle_item")
        self.assertEqual(child.get("name"), "Item Bundle Item")
        self.assertTrue(bool(child.get("istable")))
        rows = self._fields("item_bundle_item")
        for bad in DEFECTIVE_ROW_FIELDS:
            self.assertNotIn(bad, rows, f"Column '{bad}' is not in docs «Табличні частини»")
        for name in ("component", "item_variant", "qty", "uom", "conversion_factor", "cost_share"):
            self.assertIn(name, rows, name)

        self.assertEqual(rows["component"]["fieldtype"], "Link")
        self.assertEqual(rows["component"]["options"], "Item")
        self.assertTrue(bool(rows["component"].get("reqd")))

        self.assertEqual(rows["item_variant"]["fieldtype"], "Link")
        self.assertEqual(rows["item_variant"]["options"], "Item Variant")
        self.assertFalse(bool(rows["item_variant"].get("reqd")), "обов'язкова лише за умовою, перевіряється сервером")

        self.assertEqual(rows["qty"]["fieldtype"], "Float")
        self.assertTrue(bool(rows["qty"].get("reqd")))
        self.assertEqual(str(rows["qty"].get("precision")), "3")

        self.assertEqual(rows["uom"]["fieldtype"], "Link")
        self.assertEqual(rows["uom"]["options"], "UOM")
        self.assertTrue(bool(rows["uom"].get("reqd")))

        self.assertIn(rows["conversion_factor"]["fieldtype"], ("Float", "Int"))
        self.assertTrue(bool(rows["conversion_factor"].get("reqd")))
        self.assertTrue(bool(rows["conversion_factor"].get("hidden")), "службова, прихована")
        self.assertEqual(str(rows["conversion_factor"].get("precision")), "3")

        self.assertIn(rows["cost_share"]["fieldtype"], ("Float", "Percent"))
        self.assertFalse(bool(rows["cost_share"].get("reqd")))
        self.assertEqual(str(rows["cost_share"].get("precision")), "2")

    def test_doctype_installed(self):
        """Item Bundle і Item Bundle Item встановлені в базі."""
        self._require_doctype()
        self.assertTrue(frappe.db.exists("DocType", "Item Bundle Item"))
        self.assertTrue(frappe.get_meta("Item Bundle Item").istable)

    def test_base_class_and_title(self):
        """Контролер ItemBundle наслідує HiveFirmCatalog."""
        try:
            mod = importlib.import_module("beeone_app.products.doctype.item_bundle.item_bundle")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Item Bundle controller module is missing: {exc}")
        cls = getattr(mod, "ItemBundle", None)
        self.assertIsNotNone(cls, "Class ItemBundle not found in beeone_app.products.doctype.item_bundle.item_bundle")
        self.assertIn("HiveFirmCatalog", {b.__name__ for b in cls.__mro__})

    def test_title_is_bundle_item(self):
        """Подання в посиланнях — номенклатура-набір (власного найменування немає)."""
        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "bundle_item")
        search = [s.strip() for s in str(data.get("search_fields", "")).split(",") if s.strip()]
        self.assertIn("bundle_item", search)

    # ---------- permissions ----------

    def test_role_permissions_configuration(self):
        """Права в item_bundle.json відповідають розділу «Права»."""
        perms = {p["role"]: p for p in self._doctype_json().get("permissions", []) if p.get("role")}
        for role in ROLES_WRITE:
            self.assertIn(role, perms, role)
            for right in ("read", "create", "write"):
                self.assertTrue(bool(perms[role].get(right)), f"{role} must have {right}")
        for role in ROLES_READ:
            self.assertIn(role, perms, role)
            self.assertTrue(bool(perms[role].get("read")))
            self.assertFalse(bool(perms[role].get("write")), f"{role} must not write")
            self.assertFalse(bool(perms[role].get("create")), f"{role} must not create")
        allowed_writers = set(ROLES_WRITE) | {"System Manager", "Адміністратор"}
        for role, p in perms.items():
            if p.get("write") or p.get("create"):
                self.assertIn(role, allowed_writers, f"Role '{role}' must not write per docs «Права»")

    def test_role_actions_runtime(self):
        """Реальні дії під ролями: хто створює/змінює, хто лише читає, кому доступу немає."""
        self._require_doctype()
        factory = self._factory()
        existing = factory()

        for role in ROLES_WRITE:
            with self.as_user([role]):
                created = frappe.get_doc(self._values()).insert()
                self.assertTrue(bool(created.name), role)
                doc = frappe.get_doc("Item Bundle", existing.name)
                doc.comment = f"Коментар {role}"
                doc.save()
                self.assertEqual(frappe.get_doc("Item Bundle", existing.name).comment, f"Коментар {role}")
                doc.disabled = 1
                doc.save()
                doc.disabled = 0
                doc.save()

        for role in ROLES_READ:
            with self.as_user([role]):
                self.assertEqual(frappe.get_doc("Item Bundle", existing.name).name, existing.name)
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(self._values()).insert()
                doc = frappe.get_doc("Item Bundle", existing.name)
                doc.comment = "заборонено"
                with self.assertRaises(frappe.PermissionError):
                    doc.save()

        with self.as_user(["Менеджер сервісу"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Item Bundle", existing.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(self._values()).insert()

    # ---------- factory ----------

    def test_factory_make_bundle(self):
        """Фабрика створює набір номенклатури з компонентом; значення можна передати."""
        doc = self._factory()()
        self.assertTrue(frappe.db.exists("Item Bundle", doc.name))
        self.assertTrue(frappe.db.exists("Item", doc.bundle_item))
        self.assertEqual(frappe.db.get_value("Item", doc.bundle_item, "item_type"), "bundle")
        self.assertGreaterEqual(len(doc.components), 1)
        self.assertTrue(frappe.db.exists("Item", doc.components[0].component))

        second = self._factory()(comment="Подарунковий")
        self.assertEqual(second.comment, "Подарунковий")
        self.assertNotEqual(second.bundle_item, doc.bundle_item)

    def test_factory_is_idempotent(self):
        """Повторні виклики фабрики не конфліктують."""
        a, b = self._factory()(), self._factory()()
        self.assertNotEqual(a.name, b.name)

    def test_existing_factories_still_work(self):
        """make_item, make_item_uom, make_vat_rate не зламані."""
        from beeone_app.tests.factories.products import make_item, make_item_uom, make_vat_rate

        self.assertTrue(frappe.db.exists("Item", make_item().name))
        self.assertTrue(frappe.db.exists("Item UOM", make_item_uom().name))
        self.assertTrue(frappe.db.exists("VAT Rate", make_vat_rate().name))

    # ---------- minimal behaviour from the schema ----------

    def test_defaults(self):
        """Позначка вимкнена, ТЧ порожня."""
        self._require_doctype()
        doc = frappe.new_doc("Item Bundle")
        self.assertEqual(int(doc.disabled or 0), 0)
        self.assertEqual(len(doc.get("components") or []), 0)

    def test_bundle_item_required(self):
        """Без набору запис не зберігається (docs: «Не заповнено поле „Набір“»)."""
        self._require_doctype()
        values = self._values()
        values.pop("bundle_item")
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
            frappe.get_doc(values).insert(ignore_permissions=True)

    def test_link_validation_not_bypassed(self):
        """Неіснуючий набір відхиляється."""
        self._require_doctype()
        values = self._values()
        values["bundle_item"] = "NO-SUCH-ITEM"
        with self.assertRaises(frappe.LinkValidationError):
            frappe.get_doc(values).insert(ignore_permissions=True)

    def test_component_required_in_row(self):
        """Рядок складу без компонента не зберігається."""
        self._require_doctype()
        values = self._values()
        values["components"] = [{"qty": 1}]
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
            frappe.get_doc(values).insert(ignore_permissions=True)

    def test_one_bundle_per_item(self):
        """На один набір — один склад."""
        first = self._factory()()
        values = self._values()
        values["bundle_item"] = first.bundle_item
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc(values).insert(ignore_permissions=True)

    # ---------- desk ----------

    def test_desk_entry(self):
        """Item Bundle зареєстровано в робочому місці «Номенклатура»."""
        from beeone_app.products.platform import DESK

        flat = [e["doctype"] if isinstance(e, dict) else e for e in DESK["inventory"]]
        self.assertIn("Item Bundle", flat)

    # ---------- translations ----------

    def test_translations(self):
        """Назви DocType і нових полів перекладені в products/translations/uk.csv."""
        tr = self._load_uk_translations()
        for source in ("Item Bundle", "Item Bundle Item", "bundle_item", "components", "cost_share"):
            self.assertIn(source, tr, f"'{source}' must be translated in uk.csv")
            self.assertTrue(tr[source])
